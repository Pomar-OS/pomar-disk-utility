#!/usr/bin/env python3
"""Testes do Utilitário de Disco, sem tela e SEM tocar em discos reais: lsblk falso e Executor falso.
Uso: python3 teste_discos.py [caminho/do/discos.py]     SO=trecho filtra os casos; DEPURAR=1 mostra tracebacks."""
import copy
import json
import os
import shutil
import sys
import tempfile
import traceback
from importlib.machinery import SourceFileLoader
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

os.environ['QT_QPA_PLATFORM'] = 'offscreen'
os.environ['MACBOOK_DISCOS_SINCRONO'] = '1'
os.environ['MACBOOK_DISCOS_SEM_DIALOGO'] = '1'
BASE = Path(tempfile.mkdtemp(prefix='teste-discos-'))
os.environ['XDG_CONFIG_HOME'] = str(BASE / 'config')
APP = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).with_name('discos.py'))
casos = []


def caso(f):
    casos.append(f)
    return f


def no(name, typ, size, **kw):
    d = {'name': name, 'kname': kw.pop('kname', name), 'path': kw.pop('path', '/dev/' + name), 'type': typ,
         'size': size, 'fstype': None, 'fsver': None, 'label': None, 'partlabel': None, 'uuid': None,
         'parttype': None, 'mountpoints': [None], 'rm': False, 'hotplug': False, 'tran': None, 'model': None,
         'vendor': None, 'serial': None, 'ro': False, 'rota': False, 'pttype': None, 'fsused': None,
         'fsavail': None, 'fssize': None}
    d.update(kw)
    return d


def lv_raiz(pk):
    return no('vg0-root', 'lvm', 190840832000, kname='dm-0', path='/dev/mapper/vg0-root', fstype='ext4', fsver='1.0',
              label='ubuntu-root', uuid='c9b08823-7849-4e44-b26c-832c37c8204b', mountpoints=['/'],
              fsused=14104133632, fsavail=164220030976, fssize=187246264320, pkname=pk)


# O disco interno real do MacBook (lsblk de 23/12/2026), reduzido aos campos que o app usa.
SDA = no('sda', 'disk', 256060514304, tran='sata', model='SAMSUNG SSD PM85', vendor='ATA     ',
         serial='S1EVNSAF965919', pttype='gpt', children=[
             no('sda1', 'part', 209715200, fstype='vfat', fsver='FAT32', label='EFI', partlabel='EFI System Partition',
                uuid='67E3-17ED', parttype='c12a7328-f81f-11d2-ba4b-00a0c93ec93b', mountpoints=['/boot/efi'],
                fsused=16077824, fsavail=190394368, fssize=206472192),
             no('sda2', 'part', 64352321536, fstype='cs_fvault2', fsver='1', partlabel='Mac OS Yosemite',
                uuid='6913dcc2-0139-4391-b324-1e6305c8ec04', parttype='53746f72-6167-11aa-aa11-00306543ecac'),
             no('sda3', 'part', 650002432, fstype='hfsplus', label='Recovery HD', partlabel='Recovery HD',
                parttype='426f6f74-0000-11aa-aa11-00306543ecac'),
             no('sda4', 'part', 127228255744, fstype='LVM2_member', partlabel='Linux LVM',
                parttype='e6d6d379-f507-44c2-a23c-238f2a3df928', children=[lv_raiz('sda4')]),
             no('sda5', 'part', 63619203072, fstype='LVM2_member', partlabel='Linux LVM 2',
                parttype='e6d6d379-f507-44c2-a23c-238f2a3df928', children=[lv_raiz('sda5')]),
         ])
SR0 = no('sr0', 'rom', 1073741312, rm=True, tran='sata', model='MATSHITADVD-R UJ-898')
SDB = no('sdb', 'disk', 16008609792, rm=True, hotplug=True, tran='usb', model='Cruzer Blade', vendor='SanDisk',
         pttype='dos', children=[
             no('sdb1', 'part', 16007561216, fstype='vfat', fsver='FAT32', label='PENDRIVE', uuid='ABCD-1234',
                mountpoints=['/media/maria/PENDRIVE'], fsused=4000000000, fsavail=12000000000, fssize=16000000000),
         ])
SDB_DESMONTADO = copy.deepcopy(SDB)
SDB_DESMONTADO['children'][0].update(mountpoints=[None], fsused=None, fsavail=None, fssize=None)
SDC = no('sdc', 'disk', 500107862016, tran='sata', rota=True, model='HDD Interno', pttype='gpt', children=[
    no('sdc1', 'part', 500106813440, fstype='ext4', label='Dados', mountpoints=[None])])


def js(*discos):
    return json.dumps({'blockdevices': list(discos)})


DRIVE_SDA = """/org/freedesktop/UDisks2/drives/SAMSUNG_SSD_PM85_S1EVNSAF965919:
  org.freedesktop.UDisks2.Drive:
    CanPowerOff:                false
    Model:                      SAMSUNG SSD PM85
  org.freedesktop.UDisks2.Drive.Ata:
    SmartEnabled:                               true
    SmartFailing:                               {falha}
    SmartNumAttributesFailedInThePast:          2
    SmartNumAttributesFailing:                  0
    SmartNumBadSectors:                         19
    SmartPowerOnSeconds:                        0
    SmartSupported:                             true
    SmartTemperature:                           0.0
"""
BLOCO_SDA = """/org/freedesktop/UDisks2/block_devices/sda:
  org.freedesktop.UDisks2.Block:
    Device:                     /dev/sda
    Drive:                      '/org/freedesktop/UDisks2/drives/SAMSUNG_SSD_PM85_S1EVNSAF965919'
    HintSystem:                 true
    Symlinks:                   /dev/disk/by-diskseq/9
                                /dev/disk/by-id/wwn-0x5002538844584d30
  org.freedesktop.UDisks2.PartitionTable:
    Type:               gpt
"""


def main():
    from PyQt5.QtCore import QEvent, QPoint, QPointF, Qt
    from PyQt5.QtGui import QMouseEvent
    from PyQt5.QtWidgets import QApplication
    app = QApplication(sys.argv)
    spec = spec_from_file_location('discos', APP, loader=SourceFileLoader('discos', str(APP)))
    dm = module_from_spec(spec)
    spec.loader.exec_module(dm)
    dm.tema_escuro = lambda: True

    class Falso(dm.Executor):
        """Nunca executa nada: registra os comandos e devolve saídas prontas."""

        def __init__(self, lsblk, falha='false'):
            self.texto, self.chamadas, self.formatacoes, self.falha = lsblk, [], [], falha

        def rodar(self, args, timeout=30):
            self.chamadas.append(list(args))
            if args[0] == 'lsblk':
                return 0, self.texto, ''
            if args[:3] == ['udisksctl', 'info', '-b']:
                return 0, BLOCO_SDA if args[3] == '/dev/sda' else '', ''
            if args[:3] == ['udisksctl', 'info', '-d']:
                return 0, DRIVE_SDA.replace('{falha}', self.falha), ''
            if args[:2] == ['pkexec', 'fsck']:
                return 0, 'fsck.fat 4.2\n/dev/sdb1: 3 files, 10/1000 clusters', ''
            return 0, '', ''

        def _udisks_formatar(self, *a):
            self.formatacoes.append(a)
            return 0, 'ok', ''

        def destrutivos(self):
            proib = ('mkfs', 'parted', 'wipefs', 'dd', 'sgdisk', 'fdisk', 'mke2fs')
            return [c for c in self.chamadas if any(p in ' '.join(c) for p in proib)
                    or (c[:2] == ['pkexec', 'fsck'] and '-n' not in c)]

    def achar(discos, kname):
        for d in discos:
            for n in d.arvore():
                if n.kname == kname:
                    return n
        raise AssertionError(f'{kname} não encontrado')

    def clicar(w, pos):
        for t in (QEvent.MouseButtonPress, QEvent.MouseButtonRelease):
            app.sendEvent(w, QMouseEvent(t, QPointF(pos), Qt.LeftButton, Qt.LeftButton, Qt.NoModifier))

    def janela(lsblk, falha='false'):
        ex = Falso(lsblk, falha)
        j = dm.Discos(ex, intervalo=0)
        j.resize(1000, 660)
        j.show()
        app.processEvents()
        return j, ex

    @caso
    def carrega_o_lsblk_do_mac():
        ds = dm.carregar(json.loads(js(SDA, SR0)))
        assert [d.kname for d in ds] == ['sda'], ds              # leitor de DVD vazio fica de fora
        sda = ds[0]
        assert sda.sistema and not sda.externo, 'sda deveria ser o disco do sistema, interno'
        assert [p.kname for p in sda.filhos] == ['sda1', 'sda2', 'sda3', 'sda4', 'sda5']

    @caso
    def nomes_amigaveis():
        sda = dm.carregar(json.loads(js(SDA)))[0]
        nomes = {n.kname: n.nome for n in sda.arvore()}
        esperado = {'sda1': 'EFI', 'sda2': 'Macintosh HD (macOS)', 'sda3': 'Recovery', 'dm-0': 'Linux (Ubuntu)'}
        for k, v in esperado.items():
            assert nomes[k] == v, f'{k}: {nomes[k]!r} ≠ {v!r}'
        assert nomes['sda'] == 'SAMSUNG SSD PM85 Media', nomes['sda']
        assert 'LVM' in nomes['sda4'], nomes['sda4']
        sdb = dm.carregar(json.loads(js(SDB)))[0]
        assert sdb.filhos[0].nome == 'PENDRIVE' and sdb.nome.startswith('SanDisk Cruzer'), (sdb.nome, sdb.filhos[0].nome)
        vda = no('vda', 'disk', 21474836480, tran='virtio', vendor='0x1af4', pttype='gpt')
        assert dm.carregar({'blockdevices': [vda]})[0].nome == 'Disco Virtual Media'  # id PCI não vira nome

    @caso
    def volumes_sem_repetir_o_lvm():
        sda = dm.carregar(json.loads(js(SDA)))[0]
        assert [v.nome for v in dm.volumes(sda)] == ['EFI', 'Macintosh HD (macOS)', 'Recovery', 'Linux (Ubuntu)']
        todos = dm.linhas_lateral(dm.carregar(json.loads(js(SDA, SDB))), True)
        secs = [o for t, o, n in todos if t == 'secao']
        assert secs == ['Interno', 'Externo'], secs
        assert sum(1 for t, o, n in todos if t == 'item' and o.kname == 'dm-0') == 1, 'LV raiz repetido'
        vols = dm.linhas_lateral(dm.carregar(json.loads(js(SDA, SDB))), False)
        assert not any(t == 'item' and o.e_disco for t, o, n in vols), 'modo volumes mostrou disco'

    @caso
    def apagar_recusado_no_disco_do_sistema():
        ex = Falso(js(SDA, SDB))
        sda = achar(dm.carregar(json.loads(ex.texto)), 'sda')
        for n in sda.arvore():
            ok, motivo = dm.pode_apagar(n)
            assert not ok and motivo, f'pode_apagar liberou {n.kname}'
            try:
                ex.apagar(n, 'X', 'vfat', 'dos')
                raise AssertionError(f'Executor.apagar aceitou {n.kname}')
            except dm.Recusado:
                pass
        assert not ex.formatacoes, ex.formatacoes
        assert not [c for c in ex.chamadas if c[0] != 'lsblk'], ex.chamadas      # nem desmontou nada
        assert not ex.destrutivos()

    @caso
    def apagar_recusado_em_disco_interno_e_dado_velho():
        ex = Falso(js(SDA, SDC))
        sdc = achar(dm.carregar(json.loads(ex.texto)), 'sdc')
        assert not dm.pode_apagar(sdc)[0] and not dm.pode_apagar(sdc.filhos[0])[0], 'disco SATA interno liberado'
        # objeto "velho" dizendo que sda é USB: o Executor relê o lsblk e recusa
        sda = achar(dm.carregar(json.loads(js(SDA))), 'sda')
        sda.sistema, sda.tran, sda.rm = False, 'usb', True
        assert dm.pode_apagar(sda)[0]
        try:
            ex.apagar(sda, 'X', 'vfat')
            raise AssertionError('apagou sda a partir de dado velho')
        except dm.Recusado:
            pass
        assert not ex.formatacoes

    @caso
    def apagar_permitido_no_pendrive():
        ex = Falso(js(SDA, SDB))
        sdb = achar(dm.carregar(json.loads(ex.texto)), 'sdb')
        assert dm.pode_apagar(sdb)[0] and dm.pode_apagar(sdb.filhos[0])[0]
        ex.apagar(sdb, 'meu pendrive longo', 'vfat', 'dos')
        assert ['udisksctl', 'unmount', '-b', '/dev/sdb1'] in ex.chamadas, ex.chamadas
        assert ex.formatacoes == [('/dev/sdb', True, 'vfat', 'MEU PENDRIV', 'dos')], ex.formatacoes
        ex.apagar(sdb.filhos[0], 'Dados', 'ext4')
        assert ex.formatacoes[-1] == ('/dev/sdb1', False, 'ext4', 'Dados', 'dos'), ex.formatacoes
        assert not ex.destrutivos()

    @caso
    def montar_usa_o_dispositivo_certo():
        ex = Falso(js(SDA, SDB_DESMONTADO))
        ds = dm.carregar(json.loads(ex.texto))
        ex.montar(achar(ds, 'sdb1'))
        assert ex.chamadas[-1] == ['udisksctl', 'mount', '-b', '/dev/sdb1'], ex.chamadas[-1]
        for k in ('sda2', 'sda3', 'sda1', 'dm-0'):
            try:
                ex.montar(achar(ds, k))
                raise AssertionError(f'montou {k}')
            except dm.Recusado:
                pass
        try:
            ex.desmontar(achar(ds, 'dm-0'))
            raise AssertionError('desmontou a raiz')
        except dm.Recusado:
            pass
        assert dm.estado_montagem(achar(ds, 'sda2')) == 'Não montável no Linux'

    @caso
    def ejetar_so_disco_externo():
        ex = Falso(js(SDA, SDB))
        ds = dm.carregar(json.loads(ex.texto))
        ex.ejetar(achar(ds, 'sdb1'))
        assert ex.chamadas[-2:] == [['udisksctl', 'unmount', '-b', '/dev/sdb1'],
                                    ['udisksctl', 'power-off', '-b', '/dev/sdb']], ex.chamadas[-2:]
        try:
            ex.ejetar(achar(ds, 'sda'))
            raise AssertionError('ejetou sda')
        except dm.Recusado:
            pass

    @caso
    def conta_da_barra_do_volume():
        lv = achar(dm.carregar(json.loads(js(SDA))), 'dm-0')
        segs = dm.segmentos_uso(lv)
        assert [s[0] for s in segs] == ['Usado', 'Reservado', 'Livre'], segs
        assert sum(s[1] for s in segs) == lv.tamanho
        assert segs[0][1] == 14104133632 and segs[2][1] == 164220030976
        sda2 = achar(dm.carregar(json.loads(js(SDA))), 'sda2')
        assert dm.segmentos_uso(sda2) == [('Sem informação de uso', sda2.tamanho, 'outros')]

    @caso
    def conta_da_barra_do_disco():
        sda = dm.carregar(json.loads(js(SDA)))[0]
        segs = dict((s[0], s[1]) for s in dm.segmentos_uso(sda))
        assert sum(segs.values()) == sda.tamanho, segs
        assert segs['Usado'] == 14104133632 + 16077824, segs
        livre_esp = 164220030976 + 190394368 + (sda.tamanho - sum(p.tamanho for p in sda.filhos))
        assert segs['Livre'] == livre_esp, (segs['Livre'], livre_esp)
        assert segs['Outros volumes'] > 64e9, segs                # macOS, Recovery e o reservado

    @caso
    def larguras_da_barra():
        segs = [('a', 1, 'usado'), ('b', 1000, 'outros'), ('c', 0, 'livre'), ('d', 499, 'livre')]
        for larg in (100, 333, 517):
            ws = dm.larguras_barra(segs, larg)
            assert sum(ws) == larg, (larg, ws)
            assert ws[0] >= 3 and ws[2] == 0, ws
            assert abs(ws[1] - larg * 1000 / 1500) <= 4, ws
        assert dm.larguras_barra([('x', 0, 'livre')], 50) == [0]
        assert dm.tamanho_legivel(256060514304) == '256,06 GB'

    @caso
    def detecta_pendrive_novo():
        assert dm.dispositivos_novos(['sda'], ['sda', 'sdb']) == ['sdb']
        assert dm.dispositivos_novos(['sda', 'sdb'], ['sda']) == []
        j, ex = janela(js(SDA))
        assert j.item.kname == 'sda'
        assert j.verificar_mudancas() == []                       # nada mudou: não reconstrói
        ex.texto = js(SDA, SDB)
        assert j.verificar_mudancas() == ['sdb']
        assert j.item.kname == 'sdb', j.item
        assert 'Externo' in [o for t, o, n in j.lateral.linhas if t == 'secao']
        ex.texto = js(SDA)
        j.verificar_mudancas()
        assert j.item.kname == 'sda' and 'Externo' not in [o for t, o, n in j.lateral.linhas if t == 'secao']
        j.close()

    @caso
    def primeiros_socorros_somente_leitura():
        sda = dm.carregar(json.loads(js(SDA)))[0]
        plano = {v.kname: a for v, a, m in dm.plano_primeiros_socorros(sda)}
        assert plano == {'sda1': 'montado', 'sda2': 'nao_suportado', 'sda3': 'nao_suportado', 'dm-0': 'montado'}, plano
        j, ex = janela(js(SDA, SDB_DESMONTADO))
        j.lateral.escolher(achar(j.discos, 'sdb1'))
        dm.QMessageBox.question = staticmethod(lambda *a, **k: dm.QMessageBox.Yes)
        j.primeiros_socorros()
        assert ['pkexec', 'fsck', '-n', '/dev/sdb1'] in ex.chamadas, ex.chamadas
        assert 'parece estar OK' in j.ultimo_relatorio, j.ultimo_relatorio
        j.lateral.escolher(achar(j.discos, 'sda'))
        j.primeiros_socorros()
        assert not [c for c in ex.chamadas if c[:2] == ['pkexec', 'fsck'] and c[-1].startswith('/dev/sda')]
        assert 'desmontado' in j.ultimo_relatorio and 'não é verificado' in j.ultimo_relatorio, j.ultimo_relatorio
        assert not ex.destrutivos()
        j.close()

    @caso
    def smart_pelo_udisks():
        assert dm.estado_smart(DRIVE_SDA.replace('{falha}', 'false'))['estado'] == 'Verificado'
        assert dm.estado_smart(DRIVE_SDA.replace('{falha}', 'true'))['estado'] == 'Falhando'
        assert dm.estado_smart('')['estado'] == 'Não suportado'
        j, ex = janela(js(SDA), falha='true')
        assert dict(j.grade.esq)['Estado do S.M.A.R.T.'] == 'Falhando'
        assert ['udisksctl', 'info', '-d', 'SAMSUNG_SSD_PM85_S1EVNSAF965919'] in ex.chamadas
        assert not [c for c in ex.chamadas if 'smartctl' in c], 'chamou smartctl sem clique'
        j.close()

    @caso
    def le_info_do_udisks():
        props = dm.ler_info_udisks(BLOCO_SDA)
        d = {(i, k): v for i, k, v in props}
        assert d[('Block', 'Device')] == '/dev/sda'
        assert d[('Block', 'Symlinks')].count('\n') == 1, d[('Block', 'Symlinks')]
        assert d[('PartitionTable', 'Type')] == 'gpt'
        j, ex = janela(js(SDA))
        j.informacoes()
        assert j.dialogo_info.arvore.topLevelItemCount() >= 3
        j.close()

    @caso
    def botoes_protegem_o_disco_do_sistema():
        j, ex = janela(js(SDA, SDB))
        b = j.botoes
        for k in ('sda', 'sda1', 'sda2', 'sda3', 'sda4', 'dm-0'):
            j.lateral.escolher(achar(j.discos, k))
            for nome in ('apagar', 'particionar', 'ejetar', 'restaurar', 'montar'):
                assert not b[nome].isEnabled(), f'{nome} habilitado em {k}'
            assert not j.ac['apagar'].isEnabled()
        j.lateral.escolher(achar(j.discos, 'sda2'))
        assert 'Não montável no Linux' in b['montar'].toolTip(), b['montar'].toolTip()
        j.lateral.escolher(achar(j.discos, 'sdb1'))
        assert b['apagar'].isEnabled() and b['ejetar'].isEnabled() and b['montar'].isEnabled()
        assert b['montar'].rotulo == 'Desmontar'
        j.apagar_chamado = False
        j.close()

    @caso
    def folha_de_apagar_pede_o_nome():
        j, ex = janela(js(SDA, SDB))
        sdb = achar(j.discos, 'sdb')
        f = dm.FolhaApagar(j, sdb)
        assert not f.b_apagar.isEnabled()
        f.e_conf.setText('sda')
        assert not f.b_apagar.isEnabled()
        f.e_conf.setText('sdb')
        assert f.b_apagar.isEnabled()
        f.e_nome.setText('Backup')
        assert f.valores()[0] == 'Backup' and f.valores()[2] == 'dos'
        sda = achar(j.discos, 'sda')
        g = dm.FolhaApagar(j, sda)
        g.e_conf.setText('sda')
        assert not g.b_apagar.isEnabled(), 'folha liberou o disco do sistema'
        # pela janela: sda selecionado → apagar() não abre nada nem formata
        j.lateral.escolher(sda)
        j.apagar()
        assert not ex.formatacoes and 'sistema' in j.ultima_msg, j.ultima_msg
        j.close()

    @caso
    def lateral_modos_e_clique():
        j, ex = janela(js(SDA, SDB))
        n_todos = len(j.lateral.itens())
        j.definir_modo(False)
        n_vol = len(j.lateral.itens())
        assert n_vol < n_todos and n_vol == 5, (n_vol, n_todos)     # 4 internos + PENDRIVE
        j.definir_modo(True)
        alvo = None
        for r, (t, o, n) in j.lateral.retangulos():
            if t == 'item' and o.kname == 'sda3':
                alvo = r
        clicar(j.lateral, QPoint(150, int(alvo.center().y())))
        assert j.item.kname == 'sda3' and j.cab.item.nome == 'Recovery'
        # triângulo recolhe o disco
        for r, (t, o, n) in j.lateral.retangulos():
            if t == 'item' and o.kname == 'sda':
                clicar(j.lateral, QPoint(16, int(r.center().y())))
                break
        assert not any(o.kname == 'sda1' for o in j.lateral.itens()), 'não recolheu'
        j.close()

    @caso
    def pinta_nos_dois_temas():
        for escuro in (True, False):
            dm.tema_escuro = lambda e=escuro: e
            j, ex = janela(js(SDA, SDB))
            for k in ('sda', 'dm-0', 'sda2', 'sdb'):
                j.lateral.escolher(achar(j.discos, k))
                img = j.grab().toImage()
                assert not img.isNull() and img.width() > 500
            for t in ('interno', 'externo', 'volume', 'macos', 'container', 'cd'):
                assert not dm.icone_disco(t, 64).isNull()
            j.close()
        dm.tema_escuro = lambda: True

    so = os.environ.get('SO', '')
    sel = [c for c in casos if so in c.__name__]
    ok = 0
    for c in sel:
        try:
            c()
            ok += 1
            print(f'OK    discos: {c.__name__.replace("_", " ")}')
        except Exception as e:
            print(f'FALHA discos: {c.__name__.replace("_", " ")}\n        → {e}')
            if os.environ.get('DEPURAR'):
                traceback.print_exc()
    print(f'== Utilitário de Disco: {ok}/{len(sel)} OK')
    shutil.rmtree(BASE, ignore_errors=True)
    return 0 if ok == len(sel) else 1


if __name__ == '__main__':
    sys.exit(main())
