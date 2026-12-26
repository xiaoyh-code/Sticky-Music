import unittest
from unittest.mock import patch
import bridge
import display
import numpy as np


class SwitchTests(unittest.TestCase):
    def setUp(self):
        mac = patch.object(bridge, "MAC_NAME", "example mac")
        phone = patch.object(bridge, "PHONE_NAME", "")
        mac.start()
        phone.start()
        self.addCleanup(mac.stop)
        self.addCleanup(phone.stop)
        self.mac = dict(name='Example Mac', type='Computer', id='m', is_active=True)
        self.phone = dict(name='iPhone', type='Smartphone', id='p', is_active=False)
        self.browser = dict(name='Web Player (Chrome)', type='Computer', id='w', is_active=False)
        self.devices = [self.browser, self.mac, self.phone]
        bridge.menu = None

    def tearDown(self):
        bridge.menu = None

    def test_toggle(self):
        with patch.object(bridge.connect, 'auth', True), patch.object(bridge.connect, 'api',
                return_value={'devices':self.devices}) as api:
            for target in ('p','m'):
                bridge.perform('quick_switch')
                api.assert_called_with('', 'PUT', {'device_ids':[target], 'play':False})
                self.mac['is_active']=False
                self.phone['is_active']=True

    def test_missing_ambiguous_or_restricted(self):
        for devices in (self.devices[:2], self.devices+[self.phone],
                        self.devices[:2]+[dict(self.phone,is_restricted=True)]):
            self.assertIsNone(bridge.quick_target(devices)[0])

    def test_menu(self):
        with patch.object(bridge.connect, 'auth', True), patch.object(bridge.connect, 'api',
                return_value={'devices':self.devices}) as api:
            bridge.perform('devices')
            self.assertEqual(len(bridge.menu),3)
            bridge.perform('quick_switch')
            self.assertIsNone(bridge.menu)
            api.assert_called_once_with('/devices')

    def test_static_pixels(self):
        song=dict(state='playing',device='Example Mac',url='',title='Song A',artist='Artist A',position=0,duration=160)
        for portrait in (True,False):
            frames=[]
            for i in (0,1):
                with patch.object(display,'cover',return_value=display.Image.new('L',(432,432),255*i)):
                    data=display.render(dict(song,title='Track '+str(i),artist='Singer '+str(i)),portrait)[1]
                    frames.append(np.frombuffer(data,np.uint8).reshape(-1,120 if portrait else 200))
            diff=frames[0]!=frames[1]
            self.assertTrue(diff.any())
            if portrait:
                diff[68:500,6:114]=False
                diff[518:626,:]=False
            else:
                diff[24:456,6:114]=False
                diff[112:275,119:]=False
            self.assertFalse(diff.any())
