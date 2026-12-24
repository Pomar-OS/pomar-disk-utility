#!/usr/bin/env python3
"""Utilitário de Disco: discos e volumes no estilo do Disk Utility do macOS.

- Barra lateral com Interno e Externo; Visualizar ▸ Mostrar Todos os Dispositivos ou Somente Volumes.
- Cabeçalho com ícone, nome, "tipo · formato", capacidade e a barra de uso colorida (Usado, Livre, Outros volumes).
- Grade de informações, estado do S.M.A.R.T. lido do udisks (sem root) e Detalhes pelo smartctl (pkexec, no clique).
- Primeiros Socorros SOMENTE LEITURA (fsck -n em volumes desmontados), Montar/Desmontar e Ejetar pelo udisksctl,
  Informações (ⓘ) com todas as propriedades do udisks; atualiza sozinho ao ligar ou tirar um pendrive.
- SEGURANÇA: Apagar e Particionar só existem para discos removíveis/USB que não sejam o disco do sistema.
  As guardas ficam no Executor e são conferidas de novo com um lsblk novo antes de qualquer ação destrutiva.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import time

from PyQt5.QtCore import QPointF, QRectF, QSettings, QThread, QTimer, Qt, pyqtSignal
from PyQt5.QtGui import (QColor, QFont, QFontMetrics, QIcon, QKeySequence, QLinearGradient, QPainter, QPainterPath,
                         QPalette, QPen, QPixmap)
from PyQt5.QtWidgets import (QActionGroup, QApplication, QComboBox, QDialog, QFormLayout, QHBoxLayout, QLabel,
                             QLineEdit, QMainWindow, QMenu, QMessageBox, QPlainTextEdit, QPushButton, QScrollArea,
                             QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

__version__ = '1.0.1'
SERVIDOR = 'macbook-discos-' + str(os.getuid())
AZUL = QColor(10, 132, 255)
VERDE = QColor(52, 199, 89)
VERMELHO = QColor(255, 59, 48)
LARANJA = QColor(255, 159, 10)

COLUNAS = ('NAME,KNAME,PATH,TYPE,SIZE,FSTYPE,FSVER,LABEL,PARTLABEL,UUID,PARTTYPE,PARTTYPENAME,MOUNTPOINTS,'
           'RM,HOTPLUG,TRAN,MODEL,VENDOR,SERIAL,RO,ROTA,PTTYPE,FSUSED,FSAVAIL,FSSIZE')
MONTAGENS_SISTEMA = {'/', '/boot', '/boot/efi', '/usr', '/var', '/home', '[SWAP]'}
MONTAVEIS = {'ext2', 'ext3', 'ext4', 'vfat', 'exfat', 'ntfs', 'ntfs3', 'btrfs', 'xfs', 'iso9660', 'udf', 'f2fs',
             'hfsplus'}
NAO_MONTAVEIS_MAC = {'cs_fvault2', 'apfs'}
VERIFICAVEIS = {'ext2', 'ext3', 'ext4', 'vfat', 'exfat'}
PT_EFI = 'c12a7328-f81f-11d2-ba4b-00a0c93ec93b'
PT_CORESTORAGE = '53746f72-6167-11aa-aa11-00306543ecac'
PT_APFS = '7c3457ef-0000-11aa-aa11-00306543ecac'
PT_HFS = '48465300-0000-11aa-aa11-00306543ecac'
PT_RECOVERY = '426f6f74-0000-11aa-aa11-00306543ecac'
FORMATOS_APAGAR = [('ExFAT', 'exfat', 'mkfs.exfat'), ('MS-DOS (FAT)', 'vfat', 'mkfs.vfat'), ('ext4', 'ext4', 'mkfs.ext4')]
ESQUEMAS = [('Registro Mestre de Inicialização (MBR)', 'dos'), ('Mapa de Partição GUID', 'gpt')]
TIPO_PARTICAO = {'dos': {'vfat': '0x0c', 'exfat': '0x07', 'ext4': '0x83'},
                 'gpt': {'vfat': 'ebd0a0a2-b9e5-4433-87c0-68b6b72699c7', 'exfat': 'ebd0a0a2-b9e5-4433-87c0-68b6b72699c7',
                         'ext4': '0fc63daf-8483-4772-8e79-3d69d8477de4'}}
LIMITE_ROTULO = {'vfat': 11, 'exfat': 15, 'ext4': 16}


def tema_escuro():
    try:
        with open(os.path.expanduser('~/.config/macbook-aparencia')) as f:
            return f.read().strip() == 'escuro'
    except OSError:
        return QApplication.palette().color(QPalette.Window).lightness() < 128


def cores():
    if tema_escuro():
        return {'fundo': QColor(30, 30, 32), 'lateral': QColor(40, 40, 43), 'barra': QColor(44, 44, 47),
                'caixa': QColor(44, 44, 47), 'borda': QColor(255, 255, 255, 28), 'texto': QColor(235, 235, 240),
                'sec': QColor(152, 152, 157), 'livre': QColor(72, 72, 76), 'outros': QColor(142, 142, 147),
                'sel': QColor(255, 255, 255, 38), 'linha': QColor(0, 0, 0, 110)}
    return {'fundo': QColor(246, 246, 248), 'lateral': QColor(232, 232, 236), 'barra': QColor(242, 242, 244),
            'caixa': QColor(255, 255, 255), 'borda': QColor(0, 0, 0, 30), 'texto': QColor(28, 28, 30),
            'sec': QColor(110, 110, 115), 'livre': QColor(229, 229, 234), 'outros': QColor(174, 174, 178),
            'sel': QColor(0, 0, 0, 30), 'linha': QColor(0, 0, 0, 40)}


def tamanho_legivel(n):
    if n is None:
        return '—'
    n = float(n)
    for u in ('bytes', 'KB', 'MB', 'GB', 'TB'):
        if n < 1000 or u == 'TB':
            if u == 'bytes':
                return f'{n:.0f} bytes'
            return (f'{n:.2f} {u}' if u in ('GB', 'TB') else f'{n:.1f} {u}').replace('.', ',')
        n /= 1000


# ---------------------------------------------------------------- modelo (lsblk → discos e volumes)
class Disp:
    """Um disco, partição ou volume lógico, montado a partir de um nó do lsblk -J."""

    def __init__(self, d, pai=None, disco=None):
        self.nome_k = d.get('name') or ''
        self.kname = d.get('kname') or self.nome_k
        self.dev = d.get('path') or '/dev/' + self.nome_k
        self.tipo_bloco = d.get('type') or ''
        self.tamanho = int(d.get('size') or 0)
        self.fstype = d.get('fstype') or ''
        self.fsver = d.get('fsver') or ''
        self.label = (d.get('label') or '').strip()
        self.partlabel = (d.get('partlabel') or '').strip()
        self.uuid = d.get('uuid') or ''
        self.parttype = (d.get('parttype') or '').lower()
        self.parttypename = d.get('parttypename') or ''
        mps = d.get('mountpoints')
        if mps is None:
            mps = [d.get('mountpoint')]
        self.montagens = [m for m in mps if m]
        self.usado = _int(d.get('fsused'))
        self.livre = _int(d.get('fsavail'))
        self.fs_tam = _int(d.get('fssize'))
        self.rm = _bool(d.get('rm'))
        self.hotplug = _bool(d.get('hotplug'))
        self.tran = (d.get('tran') or '').lower()
        self.modelo = (d.get('model') or '').strip()
        self.fabricante = (d.get('vendor') or '').strip()
        self.serial = (d.get('serial') or '').strip()
        self.rota = _bool(d.get('rota'))
        self.pttype = d.get('pttype') or ''
        self.pai = pai
        self.disco = disco or self
        self.filhos = [Disp(f, self, self.disco) for f in d.get('children') or []]
        self.sistema = False                      # calculado em carregar() para o disco

    # ----- papéis
    @property
    def e_disco(self):
        return self.disco is self

    @property
    def e_lvm(self):
        return self.tipo_bloco == 'lvm'

    @property
    def e_container(self):
        return self.fstype in ('LVM2_member', 'crypto_LUKS') and not self.e_disco

    @property
    def montado(self):
        return bool(self.montagens)

    @property
    def montagem(self):
        return self.montagens[0] if self.montagens else ''

    def arvore(self):
        yield self
        for f in self.filhos:
            yield from f.arvore()

    @property
    def externo(self):
        """Seção Externo da barra lateral: USB ou removível, e nunca o disco do sistema."""
        d = self.disco
        return not d.sistema and (d.tran == 'usb' or d.rm or d.hotplug)

    @property
    def nome(self):
        return nome_amigavel(self)

    def __repr__(self):
        return f'<Disp {self.kname} {self.nome!r}>'


def _int(v):
    try:
        return int(v) if v is not None else None
    except (TypeError, ValueError):
        return None


def _bool(v):
    return v in (True, 1, '1', 'true')


def carregar(dados):
    """JSON do lsblk → lista de discos (Disp) com 'sistema' calculado. Ignora loop, zram e leitor de CD vazio."""
    discos = []
    for d in (dados or {}).get('blockdevices', []):
        t = d.get('type')
        if t not in ('disk', 'rom'):
            continue
        if (d.get('name') or '').startswith(('zram', 'loop', 'ram')):
            continue
        if t == 'rom' and not d.get('fstype'):
            continue
        disco = Disp(d)
        disco.sistema = any(set(n.montagens) & MONTAGENS_SISTEMA for n in disco.arvore())
        discos.append(disco)
    return discos


def nome_amigavel(x):
    if x.e_disco and not (x.fstype and not x.filhos):
        fab = '' if re.fullmatch(r'0x[0-9a-fA-F]+', x.fabricante) else x.fabricante  # id PCI (virtio), não é nome
        nome = x.modelo or fab or ('Disco Virtual' if x.tran == 'virtio' else 'Disco')
        if fab and x.modelo and x.tran == 'usb' and not x.modelo.lower().startswith(fab.lower()):
            nome = f'{fab} {x.modelo}'
        return nome + (' Media' if x.tipo_bloco == 'disk' else '')
    fs, pt = x.fstype, x.parttype
    if fs in NAO_MONTAVEIS_MAC or pt in (PT_CORESTORAGE, PT_APFS) and not fs == 'hfsplus':
        if x.disco.sistema or x.disco.tran in ('sata', ''):
            return 'Macintosh HD (macOS)'
        return x.label or 'Volume do macOS'
    if pt == PT_RECOVERY or (fs == 'hfsplus' and 'recovery' in (x.label + x.partlabel).lower()):
        return 'Recovery'
    if pt == PT_EFI or (fs == 'vfat' and x.label.upper() == 'EFI' and x.disco.sistema):
        return 'EFI'
    if x.e_lvm and '/' in x.montagens:
        return 'Linux (Ubuntu)'
    if x.e_container:
        if x.fstype == 'LVM2_member':
            raiz = any('/' in f.montagens for f in x.filhos)
            return f'Contêiner {"Linux " if raiz or x.disco.sistema else ""}LVM ({x.kname})'
        return 'Volume criptografado'
    if fs == 'swap':
        return 'Swap'
    return x.label or x.partlabel or ('Sem Título' if fs else x.nome_k)


def volumes(disco, vistos=None):
    """Os volumes de um disco, como no 'Mostrar Somente Volumes' do macOS: LVs no lugar dos PVs, sem repetir."""
    vistos = set() if vistos is None else vistos
    out = []
    if not disco.filhos:
        return [disco] if disco.fstype else []
    for p in disco.filhos:
        if p.filhos:
            for lv in p.filhos:
                if lv.kname not in vistos:
                    vistos.add(lv.kname)
                    out.append(lv)
        elif p.kname not in vistos:
            vistos.add(p.kname)
            out.append(p)
    return out


def linhas_lateral(discos, todos=True, recolhidos=()):
    """[(tipo, objeto, nível)]: ('secao', 'Interno', 0) ou ('item', Disp, nível)."""
    rows = []
    for secao in ('Interno', 'Externo'):
        ds = [d for d in discos if d.externo == (secao == 'Externo')]
        if not ds:
            continue
        rows.append(('secao', secao, 0))
        vistos = set()
        for d in ds:
            if todos:
                rows.append(('item', d, 0))
                if d.kname in recolhidos:
                    continue
                for p in d.filhos:
                    rows.append(('item', p, 1))
                    for lv in p.filhos:
                        if lv.kname not in vistos:
                            vistos.add(lv.kname)
                            rows.append(('item', lv, 2))
            else:
                for v in volumes(d, vistos):
                    rows.append(('item', v, 0))
    return rows


def montavel(x):
    return x.fstype in MONTAVEIS and not x.e_container


def removivel_seguro(x):
    """Disco em que ações destrutivas são permitidas: removível/USB e que não seja o do sistema."""
    d = x.disco
    return d.tipo_bloco == 'disk' and not d.sistema and (d.tran == 'usb' or d.rm or d.hotplug)


def pode_apagar(x):
    if x is None:
        return False, 'Nada selecionado.'
    d = x.disco
    if d.sistema:
        return False, 'Este é o disco de inicialização do sistema (macOS e Linux). Apagar não é permitido.'
    if d.tipo_bloco != 'disk':
        return False, 'Este dispositivo não pode ser apagado.'
    if not removivel_seguro(x):
        return False, 'Apagar só é permitido em discos externos (USB/removíveis).'
    if x.e_lvm or x.e_container:
        return False, 'Apague o disco inteiro para remover volumes lógicos.'
    return True, ''


def dispositivos_novos(antes, depois):
    """Nomes dos discos que apareceram entre duas leituras (listas de Disp ou de nomes)."""
    n = lambda l: {d if isinstance(d, str) else d.kname for d in l}
    return sorted(n(depois) - n(antes))


def segmentos_uso(x):
    """[(rótulo, bytes, chave_de_cor)] que somam a capacidade do item."""
    if x.e_disco and x.filhos:
        usado = livre = 0
        vistos = set()
        for v in volumes(x):
            if v.kname in vistos:
                continue
            vistos.add(v.kname)
            if v.montado and v.usado is not None and v.livre is not None:
                usado += v.usado
                livre += v.livre
        alocado = sum(p.tamanho for p in x.filhos)
        livre += max(0, x.tamanho - alocado)
        usado, livre = min(usado, x.tamanho), min(livre, max(0, x.tamanho - usado))
        outros = max(0, x.tamanho - usado - livre)
        return [s for s in (('Usado', usado, 'usado'), ('Outros volumes', outros, 'outros'), ('Livre', livre, 'livre'))
                if s[1] > 0] or [('Livre', x.tamanho, 'livre')]
    if x.usado is not None and x.livre is not None and x.montado:
        usado = min(x.usado, x.tamanho)
        livre = min(x.livre, x.tamanho - usado)
        resto = x.tamanho - usado - livre
        segs = [('Usado', usado, 'usado')]
        if resto > 0:
            segs.append(('Reservado', resto, 'outros'))
        segs.append(('Livre', livre, 'livre'))
        return segs
    return [('Não montado' if montavel(x) else 'Sem informação de uso', x.tamanho, 'outros')]


def larguras_barra(segs, largura, minimo=3):
    """Larguras inteiras proporcionais (maiores restos), cada segmento não vazio com ao menos 'minimo' px."""
    total = sum(s[1] for s in segs)
    if total <= 0 or largura <= 0:
        return [0] * len(segs)
    exatos = [s[1] * largura / total for s in segs]
    ws = [int(e) for e in exatos]
    for i in sorted(range(len(segs)), key=lambda i: exatos[i] - ws[i], reverse=True)[:largura - sum(ws)]:
        ws[i] += 1
    for i, s in enumerate(segs):
        while s[1] > 0 and ws[i] < minimo:
            j = max(range(len(ws)), key=lambda k: ws[k])
            if ws[j] <= minimo:
                break
            ws[j] -= 1
            ws[i] += 1
    return ws


def nome_formato(fs, ver=''):
    return {'ext4': 'Ext4 (Linux)', 'ext3': 'Ext3 (Linux)', 'ext2': 'Ext2 (Linux)',
            'vfat': f'MS-DOS ({ver})' if ver else 'MS-DOS (FAT)', 'exfat': 'ExFAT', 'ntfs': 'Windows NT (NTFS)',
            'hfsplus': 'Mac OS Expandido (HFS+)', 'apfs': 'APFS', 'cs_fvault2': 'CoreStorage (FileVault 2)',
            'LVM2_member': 'LVM2 (Linux)', 'crypto_LUKS': 'LUKS (criptografado)', 'swap': 'Swap (Linux)',
            'btrfs': 'Btrfs', 'xfs': 'XFS', 'iso9660': 'ISO 9660', 'udf': 'UDF', 'f2fs': 'F2FS'}.get(fs, fs or '—')


def nome_mapa(pt):
    return {'gpt': 'Mapa de Partição GUID', 'dos': 'Registro Mestre de Inicialização',
            'mac': 'Mapa de Partição Apple'}.get(pt, pt or 'Sem mapa de partição')


def conexao(x):
    t = x.disco.tran
    return {'sata': 'SATA', 'usb': 'USB', 'nvme': 'PCI-Express', 'ata': 'ATA', 'sas': 'SAS', 'mmc': 'Cartão SD',
            'ieee1394': 'FireWire'}.get(t, t.upper() if t else '—')


def tipo_item(x):
    if x.e_disco and (x.filhos or not x.fstype):
        local = 'Externo' if x.externo else 'Interno'
        meio = 'Disco Óptico' if x.tipo_bloco == 'rom' else 'Disco Físico'
        return f'{meio} {conexao(x)} {local}'
    if x.e_lvm:
        return 'Volume Lógico LVM'
    if x.e_container:
        return 'Contêiner'
    return 'Volume' if x.e_disco else 'Partição de Disco'


def subtitulo(x):
    if x.e_disco and (x.filhos or not x.fstype):
        return f'{tipo_item(x)} · {nome_mapa(x.pttype)}'
    return f'{tipo_item(x)} · {nome_formato(x.fstype, x.fsver)}'


def proprietarios(x):
    if x.fstype in ('vfat', 'exfat', 'ntfs', 'iso9660', 'udf'):
        return 'Desativados'
    if x.fstype in ('ext2', 'ext3', 'ext4', 'btrfs', 'xfs', 'f2fs', 'hfsplus'):
        return 'Ativados'
    return '—'


def estado_montagem(x):
    if x.montado:
        return 'Montado'
    if x.fstype in NAO_MONTAVEIS_MAC:
        return 'Não montável no Linux'
    if x.fstype == 'hfsplus' and x.disco.sistema:
        return 'Não montado (partição do macOS)'
    return 'Não montado' if montavel(x) else 'Não montável'


def grade_info(x, smart=None):
    """[(rótulo, valor)] em duas colunas: esquerda e direita."""
    if x.e_disco and (x.filhos or not x.fstype):
        n = len(volumes(x))
        esq = [('Localização', 'Externo' if x.externo else 'Interno'), ('Capacidade', tamanho_legivel(x.tamanho)),
               ('Contagem de Filhos', str(n)), ('Mapa de Partição', nome_mapa(x.pttype)),
               ('Estado do S.M.A.R.T.', (smart or {}).get('estado', '—'))]
        dir_ = [('Conexão', conexao(x)), ('Dispositivo', x.kname),
                ('Tipo', 'Disco Óptico' if x.tipo_bloco == 'rom' else 'Disco Rígido' if x.rota else
                 'Disco Externo' if x.tran == 'usb' else 'Disco de Estado Sólido (SSD)'),
                ('Modelo', x.modelo or '—'), ('Número de Série', x.serial or '—')]
        return esq, dir_
    esq = [('Ponto de Montagem', x.montagem or '—'), ('Capacidade', tamanho_legivel(x.tamanho)),
           ('Disponível', tamanho_legivel(x.livre) if x.montado else '—'),
           ('Usado', tamanho_legivel(x.usado) if x.montado else '—'), ('UUID', x.uuid or '—')]
    dir_ = [('Tipo', f'{tipo_item(x)} {nome_formato(x.fstype, x.fsver)}'), ('Proprietários', proprietarios(x)),
            ('Conexão', conexao(x)), ('Dispositivo', x.kname), ('Estado', estado_montagem(x))]
    return esq, dir_


def plano_primeiros_socorros(x):
    """[(volume, ação, motivo)]; ação: 'verificar', 'montado' ou 'nao_suportado'. Sempre somente leitura."""
    alvos = volumes(x) if x.e_disco and x.filhos else [x]
    out = []
    for v in alvos:
        if v.e_container:
            out.append((v, 'nao_suportado', 'contêiner (verifique os volumes dentro dele)'))
        elif v.fstype not in VERIFICAVEIS:
            out.append((v, 'nao_suportado', f'{nome_formato(v.fstype, v.fsver)} não é verificado no Linux'))
        elif v.montado:
            sist = bool(set(v.montagens) & MONTAGENS_SISTEMA)
            out.append((v, 'montado', 'volume do sistema em uso; não pode ser desmontado agora' if sist
                        else 'está montado; desmonte para verificar'))
        else:
            out.append((v, 'verificar', ''))
    return out


def ler_info_udisks(texto):
    """Saída do 'udisksctl info' → [(interface, chave, valor)], juntando linhas de continuação."""
    out, iface = [], ''
    for linha in texto.splitlines():
        if not linha.strip() or linha.startswith('/org/'):
            continue
        ind = len(linha) - len(linha.lstrip())
        s = linha.strip()
        if ind <= 2 and s.endswith(':') and s.startswith('org.'):
            iface = s[:-1].replace('org.freedesktop.UDisks2.', '')
            continue
        if ':' in s and ind <= 4:
            k, v = s.split(':', 1)
            out.append((iface, k.strip(), v.strip()))
        elif out:
            i, k, v = out[-1]
            out[-1] = (i, k, (v + '\n' + s) if v else s)
    return out


def estado_smart(info_drive):
    """Propriedades Drive.Ata do udisks → {'estado': 'Verificado'|'Falhando'|'Não suportado', 'detalhes': [...]}."""
    p = {k: v for i, k, v in ler_info_udisks(info_drive) if i == 'Drive.Ata'}
    if not p or p.get('SmartSupported') != 'true':
        return {'estado': 'Não suportado', 'detalhes': [], 'ok': None}
    if p.get('SmartEnabled') != 'true':
        return {'estado': 'Desativado', 'detalhes': [], 'ok': None}
    falhando = p.get('SmartFailing') == 'true' or int(p.get('SmartNumAttributesFailing') or 0) > 0
    det = []
    t = float(p.get('SmartTemperature') or 0)
    if t > 0:
        det.append(f'Temperatura: {t - 273.15:.0f} °C')
    seg = int(p.get('SmartPowerOnSeconds') or 0)
    if seg:
        det.append(f'Tempo ligado: {seg // 3600} h')
    if int(p.get('SmartNumBadSectors') or 0):
        det.append(f'Setores realocados: {p["SmartNumBadSectors"]}')
    if int(p.get('SmartNumAttributesFailedInThePast') or 0):
        det.append(f'Atributos com falha no passado: {p["SmartNumAttributesFailedInThePast"]}')
    return {'estado': 'Falhando' if falhando else 'Verificado', 'detalhes': det, 'ok': not falhando}


def rotulo_valido(nome, fs):
    n = ''.join(c for c in nome.strip() if c.isprintable() and c not in '"*/:<>?\\|')
    if fs == 'vfat':
        n = n.upper()
    return n[:LIMITE_ROTULO.get(fs, 16)] or 'SEM TITULO'


def formato_disponivel(prog):
    return bool(shutil.which(prog) or shutil.which(prog, path='/usr/sbin:/sbin'))


# ---------------------------------------------------------------- comandos externos (os testes trocam por falsos)
class Recusado(Exception):
    pass


class Executor:
    """Todos os comandos externos passam por aqui. As ações destrutivas conferem as guardas de novo."""

    def rodar(self, args, timeout=30):
        try:
            r = subprocess.run(args, capture_output=True, text=True, timeout=timeout,
                               env=dict(os.environ, LC_ALL='C.UTF-8'))
            return r.returncode, r.stdout, r.stderr
        except FileNotFoundError:
            return 127, '', f'{args[0]}: comando não encontrado'
        except subprocess.TimeoutExpired:
            return 124, '', 'tempo esgotado'

    # ----- leitura
    def lsblk_texto(self):
        rc, out, err = self.rodar(['lsblk', '-J', '-b', '-o', COLUNAS], 10)
        return out if rc == 0 else ''

    def lsblk(self):
        t = self.lsblk_texto()
        try:
            return json.loads(t) if t else {'blockdevices': []}
        except ValueError:
            return {'blockdevices': []}

    def info_bloco(self, dev):
        return self.rodar(['udisksctl', 'info', '-b', dev], 10)[1]

    def info_drive(self, dev):
        for i, k, v in ler_info_udisks(self.info_bloco(dev)):
            if i == 'Block' and k == 'Drive':
                obj = v.strip("'")
                if obj and obj != '/':
                    return self.rodar(['udisksctl', 'info', '-d', obj.rsplit('/', 1)[-1]], 10)[1]
        return ''

    def atual(self, x):
        """O mesmo dispositivo numa leitura nova do lsblk (evita agir sobre dados velhos)."""
        for d in carregar(self.lsblk()):
            for n in d.arvore():
                if n.kname == x.kname and n.dev == x.dev:
                    return n
        raise Recusado(f'{x.dev} não está mais conectado.')

    # ----- ações não destrutivas
    def montar(self, x):
        x = self.atual(x)
        if x.disco.sistema:
            raise Recusado('Volumes do disco do sistema não são montados por aqui.')
        if not montavel(x):
            raise Recusado(estado_montagem(x))
        return self.rodar(['udisksctl', 'mount', '-b', x.dev], 60)

    def desmontar(self, x):
        x = self.atual(x)
        if x.disco.sistema or set(x.montagens) & MONTAGENS_SISTEMA:
            raise Recusado('Volumes do sistema não podem ser desmontados.')
        return self.rodar(['udisksctl', 'unmount', '-b', x.dev], 60)

    def ejetar(self, x):
        d = self.atual(x.disco)
        if not removivel_seguro(d):
            raise Recusado('Só discos externos podem ser ejetados.')
        for v in d.arvore():
            if v.montado:
                rc, out, err = self.rodar(['udisksctl', 'unmount', '-b', v.dev], 60)
                if rc:
                    return rc, out, err
        return self.rodar(['udisksctl', 'power-off', '-b', d.dev], 60)

    def verificar(self, x):
        """Primeiros Socorros: fsck -n (só leitura, nunca repara)."""
        x = self.atual(x)
        if x.fstype not in VERIFICAVEIS:
            raise Recusado(f'{nome_formato(x.fstype)} não é verificado no Linux.')
        if x.montado:
            raise Recusado('Desmonte o volume antes de verificar.')
        return self.rodar(['pkexec', 'fsck', '-n', x.dev], 900)

    def smartctl(self, x):
        return self.rodar(['pkexec', 'smartctl', '-H', '-A', x.disco.dev], 120)

    # ----- ação destrutiva (só discos removíveis)
    def apagar(self, x, nome, fs, esquema='dos'):
        ok, motivo = pode_apagar(x)
        if not ok:
            raise Recusado(motivo)
        x = self.atual(x)                                  # confere de novo com o lsblk de agora
        ok, motivo = pode_apagar(x)
        if not ok:
            raise Recusado(motivo)
        if fs not in TIPO_PARTICAO['dos'] or esquema not in TIPO_PARTICAO:
            raise Recusado('Formato inválido.')
        inteiro = x.e_disco
        for v in (x.disco.arvore() if inteiro else x.arvore()):
            if v.montado:
                rc, out, err = self.rodar(['udisksctl', 'unmount', '-b', v.dev], 60)
                if rc:
                    raise Recusado(f'Não foi possível desmontar {v.dev}: {err.strip()}')
        return self._udisks_formatar(x.dev, inteiro, fs, rotulo_valido(nome, fs), esquema)

    def _udisks_formatar(self, dev, inteiro, fs, rotulo, esquema):
        """udisks2 Format / CreatePartitionAndFormat; o próprio udisks pede a autorização do polkit."""
        import gi
        gi.require_version('UDisks', '2.0')
        from gi.repository import GLib, UDisks
        cli = UDisks.Client.new_sync(None)

        def objeto():
            for o in cli.get_object_manager().get_objects():
                b = o.get_block()
                if b and b.props.device == dev:
                    return o
            raise Recusado(f'{dev} não encontrado no udisks.')
        vazio = GLib.Variant('a{sv}', {})
        opc_fs = {'label': GLib.Variant('s', rotulo)}
        if not inteiro:
            opc_fs['update-partition-type'] = GLib.Variant('b', True)
            objeto().get_block().call_format_sync(fs, GLib.Variant('a{sv}', opc_fs), None)
            return 0, f'{dev} apagado como {fs}.', ''
        objeto().get_block().call_format_sync(esquema, vazio, None)
        tabela = None
        for _ in range(50):
            cli.settle()
            tabela = objeto().get_partition_table()
            if tabela:
                break
            time.sleep(0.1)
        if not tabela:
            raise Recusado('A tabela de partição nova não apareceu.')
        tabela.call_create_partition_and_format_sync(1024 * 1024, 0, TIPO_PARTICAO[esquema][fs], '', vazio, fs,
                                                     GLib.Variant('a{sv}', opc_fs), None)
        return 0, f'{dev} apagado ({esquema}, {fs}).', ''


# ---------------------------------------------------------------- desenho
def simbolo(nome, cor, tam=18):
    px = QPixmap(tam, tam)
    px.fill(Qt.transparent)
    p = QPainter(px)
    p.setRenderHint(QPainter.Antialiasing)
    p.scale(tam / 24, tam / 24)
    p.setPen(QPen(cor, 1.7, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    p.setBrush(Qt.NoBrush)
    if nome == 'lateral':
        p.drawRoundedRect(QRectF(3, 5, 18, 14), 2.5, 2.5)
        p.drawLine(QPointF(9, 5), QPointF(9, 19))
    elif nome == 'visualizar':
        for y in (7, 12, 17):
            p.drawLine(QPointF(8, y), QPointF(20, y))
            p.drawPoint(QPointF(4.5, y))
    elif nome == 'socorros':                       # estetoscópio
        cam = QPainterPath()
        cam.moveTo(6, 3)
        cam.lineTo(6, 10)
        cam.cubicTo(6, 15, 13, 15, 13, 10)
        cam.lineTo(13, 3)
        p.drawPath(cam)
        cam = QPainterPath()
        cam.moveTo(9.5, 14)
        cam.cubicTo(9.5, 21, 18, 21, 18, 15)
        p.drawPath(cam)
        p.drawEllipse(QPointF(18, 13), 2.2, 2.2)
    elif nome == 'particionar':
        p.drawEllipse(QRectF(3, 3, 18, 18))
        p.drawLine(QPointF(12, 12), QPointF(12, 3))
        p.drawLine(QPointF(12, 12), QPointF(19.5, 16.5))
        p.drawLine(QPointF(12, 12), QPointF(4.5, 16.5))
    elif nome == 'apagar':
        p.drawRoundedRect(QRectF(3, 7, 18, 11), 2, 2)
        p.drawLine(QPointF(9, 10), QPointF(15, 15))
        p.drawLine(QPointF(15, 10), QPointF(9, 15))
    elif nome == 'restaurar':
        cam = QPainterPath()
        cam.arcMoveTo(QRectF(4, 4, 16, 16), 120)
        cam.arcTo(QRectF(4, 4, 16, 16), 120, -300)
        p.drawPath(cam)
        p.drawLine(QPointF(8, 5), QPointF(7.5, 9.5))
        p.drawLine(QPointF(8, 5), QPointF(3.5, 5.5))
    elif nome in ('montar', 'desmontar'):
        p.drawRoundedRect(QRectF(3, 13, 18, 7), 2, 2)
        # montar: seta para baixo (entra no disco); desmontar: seta para cima
        y0, y1 = (3, 10) if nome == 'montar' else (10, 3)
        d = -3 if nome == 'montar' else 3
        p.drawLine(QPointF(12, y0), QPointF(12, y1))
        p.drawLine(QPointF(12, y1), QPointF(9, y1 + d))
        p.drawLine(QPointF(12, y1), QPointF(15, y1 + d))
    elif nome == 'ejetar':
        p.setBrush(cor)
        cam = QPainterPath()
        cam.moveTo(12, 4)
        cam.lineTo(20, 13)
        cam.lineTo(4, 13)
        cam.closeSubpath()
        p.drawPath(cam)
        p.drawRoundedRect(QRectF(4, 16.5, 16, 2.5), 1, 1)
    elif nome == 'info':
        p.drawEllipse(QRectF(3, 3, 18, 18))
        p.drawLine(QPointF(12, 11), QPointF(12, 17))
        p.setBrush(cor)
        p.setPen(Qt.NoPen)
        p.drawEllipse(QPointF(12, 7.5), 1.3, 1.3)
    elif nome in ('seta-d', 'seta-b'):
        if nome == 'seta-d':
            p.drawLine(QPointF(9, 6), QPointF(15, 12))
            p.drawLine(QPointF(15, 12), QPointF(9, 18))
        else:
            p.drawLine(QPointF(6, 9), QPointF(12, 15))
            p.drawLine(QPointF(12, 15), QPointF(18, 9))
    p.end()
    return px


def tipo_icone(x):
    if x.e_disco and (x.filhos or not x.fstype):
        return 'cd' if x.tipo_bloco == 'rom' else ('externo' if x.externo else 'interno')
    if x.e_container:
        return 'container'
    if x.fstype in NAO_MONTAVEIS_MAC or x.fstype == 'hfsplus':
        return 'macos'
    return 'volume'


def icone_disco(tipo, tam=64):
    """Ícones de disco desenhados (interno, externo, volume, macos, container, cd)."""
    px = QPixmap(tam, tam)
    px.fill(Qt.transparent)
    p = QPainter(px)
    p.setRenderHint(QPainter.Antialiasing)
    p.scale(tam / 64, tam / 64)
    if tipo == 'cd':
        g = QLinearGradient(0, 6, 64, 58)
        g.setColorAt(0, QColor(235, 235, 240))
        g.setColorAt(0.5, QColor(190, 200, 215))
        g.setColorAt(1, QColor(225, 215, 235))
        p.setPen(QPen(QColor(120, 120, 128), 1.5))
        p.setBrush(g)
        p.drawEllipse(QRectF(6, 6, 52, 52))
        p.setBrush(QColor(250, 250, 252))
        p.drawEllipse(QRectF(26, 26, 12, 12))
        p.end()
        return px
    if tipo == 'container':
        p.setPen(QPen(QColor(142, 142, 147), 2.5, Qt.DashLine))
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(QRectF(8, 14, 48, 36), 6, 6)
        p.end()
        return px
    claro, escuro_ = {'interno': (QColor(222, 222, 226), QColor(160, 160, 166)),
                      'externo': (QColor(255, 214, 120), QColor(232, 150, 40)),
                      'volume': (QColor(214, 214, 220), QColor(150, 150, 158)),
                      'macos': (QColor(200, 220, 245), QColor(120, 150, 200))}.get(tipo, (QColor(220, 220, 224),
                                                                                         QColor(160, 160, 166)))
    corpo = QRectF(6, 16, 52, 32) if tipo in ('interno', 'externo') else QRectF(10, 20, 44, 26)
    g = QLinearGradient(0, corpo.top(), 0, corpo.bottom())
    g.setColorAt(0, claro)
    g.setColorAt(1, escuro_)
    p.setPen(QPen(QColor(90, 90, 96), 1.4))
    p.setBrush(g)
    p.drawRoundedRect(corpo, 5, 5)
    faixa = QRectF(corpo.left() + 3, corpo.bottom() - 10, corpo.width() - 6, 7)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(0, 0, 0, 45))
    p.drawRoundedRect(faixa, 2.5, 2.5)
    p.setBrush(QColor(52, 199, 89) if tipo != 'macos' else AZUL)
    p.drawEllipse(QPointF(faixa.right() - 5, faixa.center().y()), 1.8, 1.8)
    if tipo == 'externo':                          # tridente USB
        p.setPen(QPen(QColor(90, 60, 10), 1.6, Qt.SolidLine, Qt.RoundCap))
        c = QPointF(corpo.center().x(), corpo.top() + 11)
        p.drawLine(QPointF(c.x() - 7, c.y()), QPointF(c.x() + 7, c.y()))
        p.drawLine(QPointF(c.x() - 3, c.y()), QPointF(c.x(), c.y() - 4))
        p.drawLine(QPointF(c.x() + 2, c.y()), QPointF(c.x() + 4, c.y() + 3))
    p.end()
    return px


# ---------------------------------------------------------------- widgets
class Faixa(QWidget):
    """Barra pintada à mão: o Kvantum ignora o fundo vindo de folha de estilo."""

    def paintEvent(self, e):
        p = QPainter(self)
        c = cores()
        p.fillRect(self.rect(), c['barra'])
        p.setPen(c['linha'])
        p.drawLine(0, self.height() - 1, self.width(), self.height() - 1)


class Fundo(QWidget):
    def __init__(self, chave='fundo'):
        super().__init__()
        self.chave = chave

    def paintEvent(self, e):
        p = QPainter(self)
        p.fillRect(self.rect(), cores()[self.chave])
        if self.chave == 'lateral':
            p.setPen(cores()['linha'])
            p.drawLine(self.width() - 1, 0, self.width() - 1, self.height())


class BotaoBarra(QWidget):
    """Botão da barra de ferramentas: símbolo e rótulo embaixo, como no Utilitário de Disco."""
    clicado = pyqtSignal()

    def __init__(self, nome, rotulo, dica=''):
        super().__init__()
        self.nome, self.rotulo = nome, rotulo
        f = QFont(self.font())
        f.setPointSizeF(max(7.5, f.pointSizeF() * 0.8))
        self.setFont(f)
        self.setFixedSize(max(44, QFontMetrics(f).horizontalAdvance(rotulo) + 14), 46)
        self.setToolTip(dica or rotulo)
        self.setCursor(Qt.PointingHandCursor)

    def definir(self, nome, rotulo):
        self.nome, self.rotulo = nome, rotulo
        self.setFixedWidth(max(44, QFontMetrics(self.font()).horizontalAdvance(rotulo) + 14))
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        c = cores()
        if not self.isEnabled():
            p.setOpacity(0.35)
        if self.underMouse() and self.isEnabled():
            cam = QPainterPath()
            cam.addRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 6, 6)
            p.fillPath(cam, c['sel'])
        p.drawPixmap(int((self.width() - 20) / 2), 4, simbolo(self.nome, c['texto'], 20))
        p.setPen(c['sec'])
        p.drawText(QRectF(0, 26, self.width(), 18), Qt.AlignCenter, self.rotulo)

    def enterEvent(self, e):
        self.update()

    def leaveEvent(self, e):
        self.update()

    def mouseReleaseEvent(self, e):
        if self.rect().contains(e.pos()) and self.isEnabled():
            self.clicado.emit()


class Lateral(QWidget):
    """Lista pintada à mão: seções, discos (com triângulo) e volumes."""
    escolhido = pyqtSignal(object)
    H_ITEM, H_SECAO = 26, 28

    def __init__(self):
        super().__init__()
        self.linhas = []
        self.sel = None
        self.recolhidos = set()
        self.setFocusPolicy(Qt.StrongFocus)
        self.setMouseTracking(True)

    def definir(self, linhas):
        self.linhas = linhas
        self.setMinimumHeight(self.altura_total() + 8)
        self.update()

    def altura_total(self):
        return sum(self.H_SECAO if t == 'secao' else self.H_ITEM for t, _, _ in self.linhas) + 8

    def retangulos(self):
        y = 8
        for t, o, n in self.linhas:
            h = self.H_SECAO if t == 'secao' else self.H_ITEM
            yield QRectF(0, y, self.width(), h), (t, o, n)
            y += h

    def linha_em(self, pos):
        for r, l in self.retangulos():
            if r.contains(QPointF(pos)):
                return r, l
        return None, None

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        c = cores()
        p.fillRect(self.rect(), c['lateral'])
        p.setPen(c['linha'])
        p.drawLine(self.width() - 1, 0, self.width() - 1, self.height())
        f = QFont(self.font())
        fs = QFont(f)
        fs.setBold(True)
        fs.setPointSizeF(f.pointSizeF() * 0.85)
        for r, (t, o, n) in self.retangulos():
            if t == 'secao':
                p.setFont(fs)
                p.setPen(c['sec'])
                p.drawText(r.adjusted(14, 6, -8, 0), Qt.AlignLeft | Qt.AlignVCenter, o)
                continue
            escolhido = self.sel is not None and o.kname == self.sel.kname and o.dev == self.sel.dev
            if escolhido:
                cam = QPainterPath()
                cam.addRoundedRect(r.adjusted(8, 1, -8, -1), 6, 6)
                p.fillPath(cam, AZUL if self.hasFocus() else c['sel'])
            x = 14 + n * 16
            if o.e_disco and o.filhos and n == 0 and (o.kname in self.recolhidos or any(
                    l[0] == 'item' and l[2] > 0 and l[1].disco is o for l in self.linhas)):
                seta = 'seta-d' if o.kname in self.recolhidos else 'seta-b'
                p.drawPixmap(int(x), int(r.top() + 7), simbolo(seta, c['sec'], 12))
            x += 14
            p.drawPixmap(int(x), int(r.top() + 3), icone_disco(tipo_icone(o), 20))
            x += 26
            p.setFont(f)
            p.setPen(QColor(255, 255, 255) if escolhido and self.hasFocus() else c['texto'])
            fm = QFontMetrics(f)
            p.drawText(r.adjusted(x, 0, -10, 0), Qt.AlignLeft | Qt.AlignVCenter,
                       fm.elidedText(o.nome, Qt.ElideRight, int(r.width() - x - 10)))

    def mousePressEvent(self, e):
        r, l = self.linha_em(e.pos())
        if not l or l[0] != 'item':
            return
        o, n = l[1], l[2]
        if o.e_disco and e.pos().x() < 14 + n * 16 + 16:
            self.recolhidos ^= {o.kname}
            self.escolhido.emit(None)                  # a janela reconstrói as linhas
            return
        self.escolher(o)

    def escolher(self, o):
        self.sel = o
        self.update()
        self.escolhido.emit(o)

    def itens(self):
        return [o for t, o, n in self.linhas if t == 'item']

    def keyPressEvent(self, e):
        its = self.itens()
        if not its:
            return
        i = next((k for k, o in enumerate(its) if self.sel and o.kname == self.sel.kname), -1)
        if e.key() == Qt.Key_Down:
            self.escolher(its[min(len(its) - 1, i + 1)])
        elif e.key() == Qt.Key_Up:
            self.escolher(its[max(0, i - 1)])
        else:
            super().keyPressEvent(e)

    def focusInEvent(self, e):
        self.update()

    def focusOutEvent(self, e):
        self.update()


class Cabecalho(QWidget):
    def __init__(self):
        super().__init__()
        self.item = None
        self.setFixedHeight(88)

    def paintEvent(self, e):
        if not self.item:
            return
        x = self.item
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        c = cores()
        p.drawPixmap(0, 12, icone_disco(tipo_icone(x), 64))
        f = QFont(self.font())
        f.setPointSizeF(f.pointSizeF() * 1.65)
        f.setBold(True)
        p.setFont(f)
        p.setPen(c['texto'])
        larg_cap = 190
        fm = QFontMetrics(f)
        p.drawText(QRectF(78, 16, self.width() - 78 - larg_cap, 32), Qt.AlignLeft | Qt.AlignVCenter,
                   fm.elidedText(x.nome, Qt.ElideRight, self.width() - 78 - larg_cap))
        f2 = QFont(self.font())
        p.setFont(f2)
        p.setPen(c['sec'])
        p.drawText(QRectF(78, 48, self.width() - 78 - larg_cap, 22), Qt.AlignLeft | Qt.AlignVCenter, subtitulo(x))
        p.setFont(f)
        p.setPen(c['texto'])
        p.drawText(QRectF(self.width() - larg_cap, 16, larg_cap, 32), Qt.AlignRight | Qt.AlignVCenter,
                   tamanho_legivel(x.tamanho))
        if x.e_disco and x.filhos:
            n = len(volumes(x))
            p.setFont(f2)
            p.setPen(c['sec'])
            p.drawText(QRectF(self.width() - larg_cap - 40, 48, larg_cap + 40, 22), Qt.AlignRight | Qt.AlignVCenter,
                       f'Compartilhado por {n} volume{"s" if n != 1 else ""}')


class BarraUso(QWidget):
    """Barra colorida de uso com legenda (Usado / Outros volumes / Livre)."""

    def __init__(self):
        super().__init__()
        self.segs = []
        self.setFixedHeight(78)

    def cor(self, chave):
        c = cores()
        return {'usado': AZUL, 'outros': c['outros'], 'livre': c['livre']}[chave]

    def paintEvent(self, e):
        if not self.segs:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        c = cores()
        barra = QRectF(0, 6, self.width(), 22)
        cam = QPainterPath()
        cam.addRoundedRect(barra, 5, 5)
        p.save()
        p.setClipPath(cam)
        x = 0
        for (rot, n, chave), w in zip(self.segs, larguras_barra(self.segs, self.width())):
            p.fillRect(QRectF(x, barra.top(), w, barra.height()), self.cor(chave))
            if x > 0 and w:
                p.fillRect(QRectF(x, barra.top(), 1, barra.height()), c['caixa'])
            x += w
        p.restore()
        p.setPen(QPen(c['borda'], 1))
        p.setBrush(Qt.NoBrush)
        p.drawPath(cam)
        f = QFont(self.font())
        fb = QFont(f)
        fb.setBold(True)
        x = 0
        for rot, n, chave in self.segs:
            p.setPen(Qt.NoPen)
            p.setBrush(self.cor(chave))
            p.drawEllipse(QRectF(x, 40, 10, 10))
            if chave == 'livre':
                p.setPen(QPen(c['outros'], 1))
                p.setBrush(Qt.NoBrush)
                p.drawEllipse(QRectF(x, 40, 10, 10))
            p.setFont(fb)
            p.setPen(c['texto'])
            p.drawText(QRectF(x + 16, 34, 200, 20), Qt.AlignLeft | Qt.AlignVCenter, rot)
            p.setFont(f)
            p.setPen(c['sec'])
            p.drawText(QRectF(x + 16, 54, 200, 20), Qt.AlignLeft | Qt.AlignVCenter, tamanho_legivel(n))
            x += max(QFontMetrics(fb).horizontalAdvance(rot), QFontMetrics(f).horizontalAdvance(tamanho_legivel(n))) + 44


class Grade(QWidget):
    """Tabela de informações em duas colunas, numa caixa arredondada."""
    H = 30

    def __init__(self):
        super().__init__()
        self.esq, self.dir = [], []
        self.destaque = {}
        self.setMinimumHeight(5 * self.H + 2)

    def definir(self, esq, dir_, destaque=None):
        self.esq, self.dir, self.destaque = esq, dir_, destaque or {}
        self.setFixedHeight(max(len(esq), len(dir_)) * self.H + 2)
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        c = cores()
        caixa = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        cam = QPainterPath()
        cam.addRoundedRect(caixa, 8, 8)
        p.fillPath(cam, c['caixa'])
        p.setPen(QPen(c['borda'], 1))
        p.drawPath(cam)
        meio = self.width() / 2
        n = max(len(self.esq), len(self.dir))
        for i in range(1, n):
            p.drawLine(QPointF(10, i * self.H + 1), QPointF(self.width() - 10, i * self.H + 1))
        p.drawLine(QPointF(meio, 6), QPointF(meio, self.height() - 6))
        f = QFont(self.font())
        fm = QFontMetrics(f)
        for col, pares in ((0, self.esq), (1, self.dir)):
            x0 = col * meio
            for i, (k, v) in enumerate(pares):
                r = QRectF(x0 + 12, i * self.H + 1, meio - 24, self.H)
                p.setFont(f)
                p.setPen(c['texto'])
                p.drawText(r, Qt.AlignLeft | Qt.AlignVCenter, k + ':')
                kw = fm.horizontalAdvance(k + ':') + 12
                cor = self.destaque.get(k, c['sec'])
                p.setPen(cor)
                p.drawText(r, Qt.AlignRight | Qt.AlignVCenter, fm.elidedText(v, Qt.ElideMiddle, int(r.width() - kw)))


class Tarefa(QThread):
    pronto = pyqtSignal(object)

    def __init__(self, fn):
        super().__init__()
        self.fn = fn

    def run(self):
        try:
            r = self.fn()
        except Exception as e:                      # noqa: BLE001 — vira mensagem para o usuário
            r = e
        self.pronto.emit(r)


class FolhaApagar(QDialog):
    """Folha de confirmação do Apagar: nome, formato, esquema e o nome do dispositivo digitado para confirmar."""

    def __init__(self, pai, item):
        super().__init__(pai)
        self.item = item
        self.setWindowTitle('Apagar')
        self.setModal(True)
        self.setMinimumWidth(460)
        v = QVBoxLayout(self)
        v.setContentsMargins(20, 18, 20, 16)
        topo = QHBoxLayout()
        ic = QLabel()
        ic.setPixmap(icone_disco(tipo_icone(item), 56))
        topo.addWidget(ic, 0, Qt.AlignTop)
        txt = QLabel(f'<b>Apagar “{item.nome}”?</b><br><br>Apagar “{item.nome}” ({item.dev}) removerá todos os dados '
                     'armazenados nele, e isso não pode ser desfeito. Informe um nome, escolha um formato e clique '
                     'em Apagar para continuar.')
        txt.setWordWrap(True)
        topo.addWidget(txt, 1)
        v.addLayout(topo)
        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignRight)
        self.e_nome = QLineEdit('SEM TITULO')
        form.addRow('Nome:', self.e_nome)
        self.c_formato = QComboBox()
        for rot, fs, prog in FORMATOS_APAGAR:
            self.c_formato.addItem(rot if formato_disponivel(prog) else f'{rot} (indisponível)', fs)
            if not formato_disponivel(prog):
                self.c_formato.model().item(self.c_formato.count() - 1).setEnabled(False)
        self.c_formato.setCurrentIndex(next((i for i in range(self.c_formato.count())
                                             if self.c_formato.model().item(i).isEnabled()), 0))
        form.addRow('Formato:', self.c_formato)
        self.c_esquema = QComboBox()
        for rot, esq in ESQUEMAS:
            self.c_esquema.addItem(rot, esq)
        self.c_esquema.setVisible(item.e_disco)
        if item.e_disco:
            form.addRow('Esquema:', self.c_esquema)
        self.e_conf = QLineEdit()
        self.e_conf.setPlaceholderText(item.kname)
        form.addRow(f'Digite “{item.kname}”:', self.e_conf)
        v.addLayout(form)
        h = QHBoxLayout()
        h.addStretch(1)
        self.b_cancelar = QPushButton('Cancelar')
        self.b_cancelar.clicked.connect(self.reject)
        self.b_apagar = QPushButton('Apagar')
        self.b_apagar.setDefault(True)
        self.b_apagar.clicked.connect(self.accept)
        h.addWidget(self.b_cancelar)
        h.addWidget(self.b_apagar)
        v.addLayout(h)
        self.e_conf.textChanged.connect(self.conferir)
        self.e_nome.textChanged.connect(self.conferir)
        self.conferir()

    def conferir(self):
        self.b_apagar.setEnabled(self.e_conf.text().strip() == self.item.kname and bool(self.e_nome.text().strip())
                                 and pode_apagar(self.item)[0])

    def valores(self):
        return self.e_nome.text().strip(), self.c_formato.currentData(), self.c_esquema.currentData()


class DialogoTexto(QDialog):
    def __init__(self, pai, titulo, resumo, texto):
        super().__init__(pai)
        self.setWindowTitle(titulo)
        self.resize(620, 420)
        v = QVBoxLayout(self)
        l = QLabel(resumo)
        l.setWordWrap(True)
        v.addWidget(l)
        self.t = QPlainTextEdit(texto)
        self.t.setReadOnly(True)
        f = QFont('monospace')
        f.setStyleHint(QFont.Monospace)
        self.t.setFont(f)
        v.addWidget(self.t, 1)
        b = QPushButton('OK')
        b.setDefault(True)
        b.clicked.connect(self.accept)
        h = QHBoxLayout()
        h.addStretch(1)
        h.addWidget(b)
        v.addLayout(h)


class DialogoInfo(QDialog):
    """ⓘ Informações: todas as propriedades do udisks (bloco e unidade)."""

    def __init__(self, pai, item, props):
        super().__init__(pai)
        self.setWindowTitle(f'Informações de “{item.nome}”')
        self.resize(640, 560)
        v = QVBoxLayout(self)
        self.arvore = QTreeWidget()
        self.arvore.setHeaderLabels(['Propriedade', 'Valor'])
        self.arvore.setColumnWidth(0, 250)
        self.arvore.setAlternatingRowColors(True)
        grupos = {}
        for iface, k, val in props:
            g = grupos.get(iface)
            if g is None:
                g = grupos[iface] = QTreeWidgetItem(self.arvore, [iface or 'Geral'])
                g.setFirstColumnSpanned(True)
                g.setExpanded(True)
            QTreeWidgetItem(g, [k, val.replace('\n', '  ')])
        v.addWidget(self.arvore, 1)
        b = QPushButton('OK')
        b.clicked.connect(self.accept)
        h = QHBoxLayout()
        h.addStretch(1)
        h.addWidget(b)
        v.addLayout(h)


class Pizza(QWidget):
    def __init__(self, disco):
        super().__init__()
        self.disco = disco
        self.setMinimumSize(260, 260)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        c = cores()
        lado = min(self.width(), self.height()) - 20
        r = QRectF((self.width() - lado) / 2, 10, lado, lado)
        paleta = [AZUL, QColor(52, 199, 89), QColor(255, 159, 10), QColor(175, 82, 222), QColor(255, 55, 95)]
        partes = [(p_.nome, p_.tamanho) for p_ in self.disco.filhos] or [(self.disco.nome, self.disco.tamanho)]
        livre = self.disco.tamanho - sum(t for _, t in partes) if self.disco.filhos else 0
        if livre > 0:
            partes.append(('Livre', livre))
        total = sum(t for _, t in partes) or 1
        ang = 90 * 16
        for i, (nome, t) in enumerate(partes):
            span = -int(round(t / total * 360 * 16))
            p.setPen(QPen(c['caixa'], 2))
            p.setBrush(c['livre'] if nome == 'Livre' else paleta[i % len(paleta)])
            p.drawPie(r, ang, span)
            ang += span


class DialogoParticoes(QDialog):
    """Particionar (visual): mostra a divisão atual do disco externo. A criação de partições não é feita aqui."""

    def __init__(self, pai, disco):
        super().__init__(pai)
        self.setWindowTitle(f'Particionar “{disco.nome}”')
        self.resize(560, 360)
        h = QHBoxLayout(self)
        h.addWidget(Pizza(disco), 1)
        v = QVBoxLayout()
        linhas = '<br>'.join(f'<b>{p.nome}</b> — {tamanho_legivel(p.tamanho)} · {nome_formato(p.fstype, p.fsver)}'
                             for p in disco.filhos) or 'Sem partições.'
        l = QLabel(f'{linhas}<br><br>Para mudar a divisão, use <b>Apagar</b> e crie um volume novo. '
                   'Redimensionar partições não é oferecido, para proteger os dados.')
        l.setWordWrap(True)
        v.addWidget(l)
        v.addStretch(1)
        b = QPushButton('OK')
        b.clicked.connect(self.accept)
        v.addWidget(b, 0, Qt.AlignRight)
        h.addLayout(v, 1)


# ---------------------------------------------------------------- janela
class Discos(QMainWindow):
    def __init__(self, executor=None, intervalo=2500):
        super().__init__()
        self.ex = executor or Executor()
        self.cfg = QSettings('macbook', 'discos')
        self.todos = self.cfg.value('todos', 'true') == 'true'
        self.discos = []
        self.item = None
        self.smart = {}                          # kname → (instante, estado)
        self._lsblk = None
        self._tarefas = []
        self.ultima_msg = ''
        self.setWindowTitle('Utilitário de Disco')
        self.resize(980, 640)
        self.setMinimumSize(760, 480)
        self._montar()
        self._menus()
        self.recarregar()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.verificar_mudancas)
        if intervalo:
            self.timer.start(intervalo)

    # ---------- montagem
    def _montar(self):
        central = Fundo('fundo')
        h = QHBoxLayout(central)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)
        self.lateral = Lateral()
        self.lateral.escolhido.connect(self._escolhido)
        self.rolagem = QScrollArea()
        self.rolagem.setWidget(self.lateral)
        self.rolagem.setWidgetResizable(True)
        self.rolagem.setFrameShape(QScrollArea.NoFrame)
        self.rolagem.setFixedWidth(262)
        self.rolagem.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        h.addWidget(self.rolagem)
        direita = QWidget()
        v = QVBoxLayout(direita)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        barra = Faixa()
        barra.setFixedHeight(54)
        bh = QHBoxLayout(barra)
        bh.setContentsMargins(10, 2, 10, 2)
        bh.setSpacing(2)
        self.b_lateral = BotaoBarra('lateral', '', 'Mostrar/Ocultar Barra Lateral')
        self.b_lateral.setFixedWidth(34)
        self.b_lateral.clicado.connect(lambda: self.rolagem.setVisible(not self.rolagem.isVisible()))
        bh.addWidget(self.b_lateral)
        self.b_visualizar = BotaoBarra('visualizar', 'Visualizar')
        self.b_visualizar.clicado.connect(self._menu_visualizar)
        bh.addWidget(self.b_visualizar)
        bh.addStretch(1)
        self.botoes = {}
        for k, rot, dica, f in (('socorros', 'Primeiros Socorros', 'Verificar o volume (somente leitura)',
                                 self.primeiros_socorros),
                                ('particionar', 'Particionar', 'Particionar (só discos externos)', self.particionar),
                                ('apagar', 'Apagar', 'Apagar (só discos externos)', self.apagar),
                                ('restaurar', 'Restaurar', 'Restaurar não está disponível', lambda: None),
                                ('montar', 'Montar', 'Montar ou desmontar', self.montar_desmontar),
                                ('ejetar', 'Ejetar', 'Ejetar o disco externo', self.ejetar),
                                ('info', 'Informações', 'Informações (⌘I)', self.informacoes)):
            b = BotaoBarra(k, rot, dica)
            b.clicado.connect(f)
            self.botoes[k] = b
            bh.addWidget(b)
        v.addWidget(barra)
        corpo = QWidget()
        cv = QVBoxLayout(corpo)
        cv.setContentsMargins(24, 16, 24, 16)
        cv.setSpacing(14)
        self.cab = Cabecalho()
        cv.addWidget(self.cab)
        self.uso = BarraUso()
        cv.addWidget(self.uso)
        self.grade = Grade()
        cv.addWidget(self.grade)
        linha = QHBoxLayout()
        self.l_smart = QLabel()
        linha.addWidget(self.l_smart, 1)
        self.b_smart = QPushButton('Detalhes do S.M.A.R.T.…')
        self.b_smart.clicked.connect(self.detalhes_smart)
        linha.addWidget(self.b_smart)
        cv.addLayout(linha)
        self.l_status = QLabel()
        self.l_status.setWordWrap(True)
        cv.addWidget(self.l_status)
        cv.addStretch(1)
        v.addWidget(corpo, 1)
        h.addWidget(direita, 1)
        self.setCentralWidget(central)
        self.vazio = QLabel('Nenhum disco encontrado.')

    def _menus(self):
        mb = self.menuBar()
        m = mb.addMenu('Arquivo')
        a = m.addAction('Informações', self.informacoes)
        a.setShortcut(QKeySequence('Ctrl+I'))
        m.addSeparator()
        a = m.addAction('Fechar Janela', self.close)
        a.setShortcut(QKeySequence('Ctrl+W'))
        m = mb.addMenu('Editar')
        self.ac = {}
        for k, rot, atalho, f in (('socorros', 'Primeiros Socorros…', 'Ctrl+Alt+F', self.primeiros_socorros),
                                  ('particionar', 'Particionar…', 'Ctrl+Alt+P', self.particionar),
                                  ('apagar', 'Apagar…', 'Ctrl+Shift+E', self.apagar),
                                  ('restaurar', 'Restaurar…', '', lambda: None),
                                  ('montar', 'Montar', 'Ctrl+Shift+M', self.montar_desmontar),
                                  ('ejetar', 'Ejetar', 'Ctrl+E', self.ejetar)):
            a = m.addAction(rot, f)
            if atalho:
                a.setShortcut(QKeySequence(atalho))
            self.ac[k] = a
        m = mb.addMenu('Visualizar')
        grupo = QActionGroup(self)
        self.a_volumes = m.addAction('Mostrar Somente Volumes', lambda: self.definir_modo(False))
        self.a_todos = m.addAction('Mostrar Todos os Dispositivos', lambda: self.definir_modo(True))
        for a, at in ((self.a_volumes, 'Ctrl+1'), (self.a_todos, 'Ctrl+2')):
            a.setCheckable(True)
            a.setShortcut(QKeySequence(at))
            grupo.addAction(a)
        (self.a_todos if self.todos else self.a_volumes).setChecked(True)
        m.addSeparator()
        a = m.addAction('Mostrar/Ocultar Barra Lateral', lambda: self.rolagem.setVisible(not self.rolagem.isVisible()))
        a.setShortcut(QKeySequence('Ctrl+Alt+S'))
        a = m.addAction('Atualizar', self.recarregar)
        a.setShortcut(QKeySequence('Ctrl+R'))
        m = mb.addMenu('Janela')
        a = m.addAction('Minimizar', self.showMinimized)
        a.setShortcut(QKeySequence('Ctrl+M'))
        m = mb.addMenu('Ajuda')
        m.addAction('Sobre o Utilitário de Disco', lambda: QMessageBox.about(
            self, 'Utilitário de Disco', f'Utilitário de Disco {__version__}\n\nApagar e Particionar só funcionam em '
            'discos externos; o disco do sistema é protegido.'))

    def _menu_visualizar(self):
        m = QMenu(self)
        m.addAction(self.a_volumes)
        m.addAction(self.a_todos)
        m.exec_(self.b_visualizar.mapToGlobal(self.b_visualizar.rect().bottomLeft()))

    def definir_modo(self, todos):
        self.todos = todos
        self.cfg.setValue('todos', 'true' if todos else 'false')
        (self.a_todos if todos else self.a_volumes).setChecked(True)
        self._atualizar_lateral()
        its = self.lateral.itens()
        if self.item and not any(o.kname == self.item.kname for o in its) and its:
            self.lateral.escolher(its[0])

    # ---------- dados
    def recarregar(self, texto=None):
        texto = self.ex.lsblk_texto() if texto is None else texto
        self._lsblk = texto
        try:
            dados = json.loads(texto) if texto else {'blockdevices': []}
        except ValueError:
            dados = {'blockdevices': []}
        antes = self.discos
        self.discos = carregar(dados)
        novos = dispositivos_novos(antes, self.discos) if antes else []
        self._atualizar_lateral()
        alvo = None
        if novos:
            alvo = self._achar(novos[0])
        elif self.item:
            alvo = self._achar(self.item.kname, self.item.dev)
        its = self.lateral.itens()
        if alvo is None or not any(o is alvo for o in its):
            alvo = its[0] if its else None
        if alvo:
            self.lateral.escolher(alvo)
        else:
            self.item = None
            self.lateral.sel = None
            self.mostrar(None)
        return novos

    def _achar(self, kname, dev=None):
        for d in self.discos:
            for n in d.arvore():
                if n.kname == kname and (dev is None or n.dev == dev):
                    return n
        return None

    def _atualizar_lateral(self):
        self.lateral.definir(linhas_lateral(self.discos, self.todos, self.lateral.recolhidos))
        if self.item:
            self.lateral.sel = self._achar(self.item.kname, self.item.dev)

    def verificar_mudancas(self):
        """Chamado a cada 2,5 s: relê o lsblk e só reconstrói se algo mudou (pendrive ligado/tirado, montagem)."""
        t = self.ex.lsblk_texto()
        if t and t != self._lsblk:
            return self.recarregar(t)
        return []

    def _escolhido(self, o):
        if o is None:
            self._atualizar_lateral()
            return
        self.item = o
        self.mostrar(o)

    # ---------- exibição
    def smart_de(self, disco):
        if disco.tipo_bloco != 'disk':
            return None
        t, est = self.smart.get(disco.kname, (0, None))
        if est is None or time.time() - t > 60:
            est = estado_smart(self.ex.info_drive(disco.dev))
            self.smart[disco.kname] = (time.time(), est)
        return est

    def mostrar(self, x):
        self.cab.item = x
        self.cab.update()
        if x is None:
            self.uso.segs = []
            self.grade.definir([], [])
            self.l_smart.setText('')
            self.b_smart.hide()
            self.atualizar_acoes()
            return
        self.uso.segs = segmentos_uso(x)
        self.uso.update()
        smart = self.smart_de(x.disco) if x.e_disco and (x.filhos or not x.fstype) else None
        esq, dir_ = grade_info(x, smart)
        dest = {}
        if smart and smart['ok'] is not None:
            dest['Estado do S.M.A.R.T.'] = VERDE if smart['ok'] else VERMELHO
        if estado_montagem(x) == 'Não montável no Linux':
            dest['Estado'] = LARANJA
        self.grade.definir(esq, dir_, dest)
        c = cores()
        if smart:
            det = ' · '.join(smart['detalhes'])
            self.l_smart.setText(f'<span style="color:{c["sec"].name()}">{det}</span>' if det else '')
            self.b_smart.setVisible(smart['ok'] is not None)
        else:
            self.l_smart.setText('')
            self.b_smart.hide()
        self.atualizar_acoes()

    def atualizar_acoes(self):
        x = self.item
        b = self.botoes
        tem = x is not None
        b['socorros'].setEnabled(tem)
        b['info'].setEnabled(tem)
        b['restaurar'].setEnabled(False)
        ok, motivo = pode_apagar(x)
        b['apagar'].setEnabled(ok)
        b['apagar'].setToolTip('Apagar' if ok else f'Apagar indisponível: {motivo}')
        part = tem and removivel_seguro(x)
        b['particionar'].setEnabled(bool(part))
        b['ejetar'].setEnabled(bool(part))
        rot, nome, pode, dica = self.estado_montar(x)
        b['montar'].definir(nome, rot)
        b['montar'].setEnabled(pode)
        b['montar'].setToolTip(dica)
        for k, a in self.ac.items():
            a.setEnabled(b[k].isEnabled())
        self.ac['montar'].setText(rot)

    def estado_montar(self, x):
        """(rótulo, símbolo, habilitado, dica)."""
        if x is None:
            return 'Montar', 'montar', False, ''
        if x.disco.sistema:
            if x.fstype in NAO_MONTAVEIS_MAC:
                return 'Montar', 'montar', False, 'Não montável no Linux'
            return ('Desmontar' if x.montado else 'Montar'), ('desmontar' if x.montado else 'montar'), False, \
                'Volume do disco do sistema'
        alvos = [x] if not (x.e_disco and x.filhos) else [v for v in volumes(x)]
        if any(v.montado for v in alvos):
            return 'Desmontar', 'desmontar', True, 'Desmontar'
        if any(montavel(v) for v in alvos):
            return 'Montar', 'montar', True, 'Montar'
        return 'Montar', 'montar', False, estado_montagem(x)

    def status(self, msg):
        self.ultima_msg = msg
        self.l_status.setText(msg)

    # ---------- ações
    def em_fundo(self, fn, ao_terminar):
        if os.environ.get('MACBOOK_DISCOS_SINCRONO'):
            try:
                r = fn()
            except Exception as e:                  # noqa: BLE001
                r = e
            ao_terminar(r)
            return
        t = Tarefa(fn)
        t.pronto.connect(ao_terminar)
        t.finished.connect(lambda: self._tarefas.remove(t) if t in self._tarefas else None)
        self._tarefas.append(t)
        t.start()

    def _resultado(self, acao):
        def f(r):
            if isinstance(r, Exception):
                self.status(f'{acao}: {r}')
            else:
                rc, out, err = r
                self.status(f'{acao}: concluído.' if rc == 0 else f'{acao} falhou: {(err or out).strip()}')
            self.recarregar()
        return f

    def montar_desmontar(self):
        x = self.item
        if not x:
            return
        rot, _, pode, _ = self.estado_montar(x)
        if not pode:
            return
        alvos = [x] if not (x.e_disco and x.filhos) else volumes(x)
        if rot == 'Desmontar':
            fn = lambda: self._varios(self.ex.desmontar, [v for v in alvos if v.montado])
        else:
            fn = lambda: self._varios(self.ex.montar, [v for v in alvos if montavel(v) and not v.montado])
        self.status(f'{rot}…')
        self.em_fundo(fn, self._resultado(rot))

    @staticmethod
    def _varios(f, alvos):
        r = (0, '', '')
        for v in alvos:
            r = f(v)
            if r[0]:
                return r
        return r

    def ejetar(self):
        x = self.item
        if not x or not removivel_seguro(x):
            return
        self.status(f'Ejetando “{x.disco.nome}”…')
        self.em_fundo(lambda: self.ex.ejetar(x.disco), self._resultado('Ejetar'))

    def apagar(self):
        x = self.item
        ok, motivo = pode_apagar(x)
        if not ok:
            self.status(motivo)
            return
        folha = FolhaApagar(self, x)
        if folha.exec_() != QDialog.Accepted:
            return
        nome, fs, esq = folha.valores()
        self.status(f'Apagando “{x.nome}”…')
        self.em_fundo(lambda: self.ex.apagar(x, nome, fs, esq or 'dos'), self._resultado('Apagar'))

    def particionar(self):
        x = self.item
        if x and removivel_seguro(x):
            DialogoParticoes(self, x.disco).exec_()

    def primeiros_socorros(self):
        x = self.item
        if not x:
            return
        plano = plano_primeiros_socorros(x)
        if any(a == 'verificar' for _, a, _ in plano):
            r = QMessageBox.question(self, 'Primeiros Socorros',
                                     f'Executar Primeiros Socorros em “{x.nome}”?\n\nA verificação é somente leitura '
                                     '(fsck -n): procura erros, mas não altera nada.',
                                     QMessageBox.Cancel | QMessageBox.Yes, QMessageBox.Yes)
            if r != QMessageBox.Yes:
                return
        self.status('Executando Primeiros Socorros…')
        self.em_fundo(lambda: self._executar_socorros(plano), lambda r: self._fim_socorros(x, r))

    def _executar_socorros(self, plano):
        linhas, erros = [], 0
        for v, acao, motivo in plano:
            if acao != 'verificar':
                linhas.append(f'“{v.nome}” ({v.kname}): {motivo}.')
                continue
            linhas.append(f'Verificando “{v.nome}” ({v.dev})…')
            try:
                rc, out, err = self.ex.verificar(v)
            except Recusado as e:
                linhas.append(f'  {e}')
                continue
            linhas += ['  ' + l for l in (out + err).strip().splitlines()]
            if rc in (126, 127):
                linhas.append('  Verificação cancelada (autorização negada).')
            elif rc == 0:
                linhas.append(f'  O volume “{v.nome}” parece estar OK.')
            else:
                erros += 1
                linhas.append(f'  Foram encontrados problemas (código {rc}). Nada foi alterado; faça uma cópia dos '
                              'dados e repare o volume num terminal se necessário.')
        return erros, '\n'.join(linhas)

    def _fim_socorros(self, x, r):
        if isinstance(r, Exception):
            self.status(f'Primeiros Socorros: {r}')
            return
        erros, texto = r
        resumo = (f'O processo de Primeiros Socorros em “{x.nome}” foi concluído.' if not erros else
                  f'Primeiros Socorros encontrou problemas em “{x.nome}”.')
        self.status(resumo)
        self.ultimo_relatorio = texto
        if not os.environ.get('MACBOOK_DISCOS_SEM_DIALOGO'):
            DialogoTexto(self, 'Primeiros Socorros', resumo, texto).exec_()

    def informacoes(self):
        x = self.item
        if not x:
            return
        props = [('Utilitário de Disco', 'Nome', x.nome), ('Utilitário de Disco', 'Tipo', subtitulo(x)),
                 ('Utilitário de Disco', 'Disco do sistema', 'Sim' if x.disco.sistema else 'Não')]
        props += ler_info_udisks(self.ex.info_bloco(x.dev))
        if x.e_disco:
            props += [p for p in ler_info_udisks(self.ex.info_drive(x.dev)) if p[0].startswith('Drive')]
        self.dialogo_info = DialogoInfo(self, x, props)
        if not os.environ.get('MACBOOK_DISCOS_SEM_DIALOGO'):
            self.dialogo_info.exec_()

    def detalhes_smart(self):
        x = self.item
        if not x:
            return
        self.status('Lendo o S.M.A.R.T. com smartctl…')

        def fim(r):
            if isinstance(r, Exception):
                self.status(str(r))
                return
            rc, out, err = r
            self.status('')
            if rc in (126, 127) and not out:
                self.status('smartctl: autorização negada ou programa ausente.')
                return
            DialogoTexto(self, 'S.M.A.R.T.', f'smartctl -H -A {x.disco.dev}', out or err).exec_()
        self.em_fundo(lambda: self.ex.smartctl(x), fim)

    def closeEvent(self, e):
        for t in list(self._tarefas):
            t.wait(2000)
        super().closeEvent(e)


def main():
    if '--version' in sys.argv:
        print(f'macbook-discos {__version__}')
        return
    for k, v in (('XDG_CURRENT_DESKTOP', 'KDE'), ('KDE_FULL_SESSION', 'true'), ('KDE_SESSION_VERSION', '5')):
        os.environ.setdefault(k, v)
    from PyQt5.QtNetwork import QLocalServer, QLocalSocket
    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
    app = QApplication(sys.argv)
    __import__('importlib.util').util.find_spec('macmenu') and __import__('macmenu').instalar(app)  # menu de texto do Mac
    app.setApplicationName('Utilitário de Disco')
    app.setDesktopFileName('macbook-discos')
    app.setWindowIcon(QIcon.fromTheme('gnome-disk-utility', QIcon(icone_disco('interno', 128))))
    s = QLocalSocket()
    s.connectToServer(SERVIDOR)
    if s.waitForConnected(300):
        s.write(b'mostrar')
        s.flush()
        s.waitForBytesWritten(300)
        return
    j = Discos()
    QLocalServer.removeServer(SERVIDOR)
    srv = QLocalServer()
    srv.listen(SERVIDOR)

    def focar():
        j.showNormal()
        j.raise_()
        j.activateWindow()
        if shutil.which('wmctrl'):
            subprocess.call(['wmctrl', '-ia', hex(int(j.winId()))], stderr=subprocess.DEVNULL)

    def nova():
        con = srv.nextPendingConnection()
        con.readyRead.connect(lambda: (con.readAll(), focar()))
    srv.newConnection.connect(nova)
    j.show()
    if shutil.which('wmctrl'):           # o KWin às vezes abre sem foco (prevenção de roubo de foco)
        QTimer.singleShot(250, lambda: subprocess.call(['wmctrl', '-ia', hex(int(j.winId()))],
                                                       stderr=subprocess.DEVNULL))
    sys.exit(app.exec_())


if __name__ == '__main__':
    main()
