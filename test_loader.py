import runpy, unittest, json
from unittest.mock import patch
from subprocess import CompletedProcess
main = runpy.run_path('esim')['main']

def reply(data,code=0):
    return CompletedProcess([],0,json.dumps(dict(type='lpa',payload=dict(code=code,data=data))).encode(),b'')

class TestLoader(unittest.TestCase):
    def exercise(self,action,answers,responses):
        with patch('sys.argv',['esim',action]),patch('os.path.exists',return_value=True),patch('os.access',return_value=True),patch('subprocess.run',side_effect=responses) as p,patch('builtins.input',side_effect=answers),patch('getpass.getpass',side_effect=['LPA:1$example.org$test','']):
            main()
            return [c.args[0][2:] for c in p.call_args_list]

    def test_install(self):
        self.assertEqual(self.exercise('install',['INSTALL'],[reply([]),reply(None),reply([dict(iccid='12345678')])]),[['list'],['download','-a','LPA:1$example.org$test'],['list']])

    def test_cancel(self):
        self.assertEqual(self.exercise('install',['no'],[reply([])]),[['list']])

    def test_enable(self):
        self.assertEqual(self.exercise('enable',['1','ENABLE'],[reply([dict(iccid='12345678')]),reply(None),reply([dict(iccid='12345678',profileState='enabled')])])[1],['enable','12345678'])

    def test_failed_probe(self):
        with self.assertRaises(SystemExit):
            self.exercise('install',[],[reply(None,-1)])


    def test_slots(self):
        def mapped(n):
            return f"Executor '0': slot '{n}'"
        status = "Slot '1': 'state-active-esim-no-profiles'"
        for target, results, answer, writes in [
            ('1',[mapped(0),status,'',mapped(1)],'SWITCH',1),
            ('0',[mapped(1),'',mapped(0)],'SWITCH',1),
            ('1',[mapped(1)],'',0),
            ('1',[mapped(0),status],'no',0)]:
            with patch.dict(main.__globals__, mbim=unittest.mock.Mock(side_effect=results)), patch('time.sleep'), patch('builtins.input',return_value=answer):
                main.__globals__['switch_slot'](target)
                commands = [c.args[0] for c in main.__globals__['mbim'].call_args_list]
                self.assertEqual([c for c in commands if '--ms-set' in c],['--ms-set-device-slot-mappings='+target]*writes)


    def test_bridge_real_lpac(self):
        commands = []
        def fake(option):
            commands.append(option)
            if 'mappings' in option:
                return "Executor '0': slot '1'"
            if 'open-channel' in option:
                return 'status: 144\n channel: 2\n response: none'
            if 'apdu=' in option:
                return 'status: 144\n response: BF:2D:02:A0:00'
            return ''
        with patch.dict(main.__globals__,mbim=fake,env={'LPAC_APDU':'mbim'}):
            self.assertEqual(main.__globals__['run']('list'),[])
        self.assertIn('command=82e2910003bf2d00',commands[2])
        self.assertIn('close-channel=channel=2',commands[-1])

    def test_select_retry(self):
        scope = main.__globals__
        bridge = scope['Bridge']()
        fake = unittest.mock.Mock(side_effect=[RuntimeError('SelectFailed'),
                                              'status: 144\nchannel: 3',''])
        with patch.dict(scope,mbim=fake):
            self.assertEqual(bridge.answer('AT+CCHO="A0000005591010FFFFFFFF8900000100"'),'+CCHO: 1')
            bridge.close()
        for call,value in zip(fake.call_args_list,['selectp2arg=4,','selectp2arg=12,','close-channel=channel=3,']):
            self.assertIn(value,call.args[0])

    def test_no_retry_timeout(self):
        scope = main.__globals__
        fake = unittest.mock.Mock(side_effect=RuntimeError('timeout'))
        with patch.dict(scope,mbim=fake), self.assertRaisesRegex(RuntimeError,'timeout'):
            scope['Bridge']().answer('AT+CCHO="A0000005591010FFFFFFFF8900000100"')
        self.assertEqual(fake.call_count,1)

    def test_qmi_lpac(self):
        scope=main.__globals__
        responses=["Physical slot 2:\nSlot status: active\nLogical slot: 1\nIs eUICC: yes\n","CID: '5'","Open Logical Channel operation successfully completed: 2",
                   "Send APDU operation successfully completed:\n BF:2D:02:A0:00:90:00\n",""]
        with patch.dict(scope,current_slot=lambda:'1',env={'LPAC_APDU':'qmi'}),patch.object(scope['QmiBridge'],'query',side_effect=responses) as query:
            self.assertEqual(scope['run']('list'),[])
            query.assert_called_with('--uim-close-logical-channel=1,2',release=True)

    def test_logical_only(self):
        bridge=main.__globals__['QmiBridge']()
        replies=["Physical slot 2:\nSlot status: active\nLogical slot: 1\nIs eUICC: yes\n","CID: '4'",RuntimeError('SimFileNotFound'),'']
        with patch.object(bridge,'query',side_effect=replies) as q:
            with self.assertRaisesRegex(RuntimeError,'SimFileNotFound'):
                bridge.answer('AT+CCHO="A0000005591010FFFFFFFF8900000100"')
            bridge.close()
            q.assert_called_with('--uim-noop',release=True)

    def test_firmware(self):
        scope=main.__globals__
        replies = [CompletedProcess([],0,'{"Devices":[{"Vendor":"Quectel","DeviceId":"'+ 'a'*40 +'","Version":"old"}]}'),
                   CompletedProcess([],0,'{"Devices":[{"Releases":[{"Version":"new"}]}]}')]
        with patch.dict(scope,revision_checks=lambda:None,mbim=lambda opt:"Firmware info: 'test'\nDevice ID: 'private'"),patch('subprocess.run',side_effect=replies),patch('builtins.print') as out:
            scope['firmware']()
            out.assert_any_call('Cached update versions:', 'new')
            self.assertNotIn('private',str(out.call_args_list))

    def test_restore(self):
        scope=main.__globals__
        mapper=unittest.mock.Mock()
        with patch.dict(scope,current_slot=lambda:'0',mbim=lambda opt:'state-active-esim-no-profiles',map_and_verify=mapper,run=unittest.mock.Mock(side_effect=SystemExit(1))),patch('builtins.input',return_value='SWITCH'),self.assertRaises(SystemExit):
            scope['probe']()
        self.assertEqual([x.args[0] for x in mapper.call_args_list],['1','0'])

    def test_versions(self):
        scope=main.__globals__
        replies=[CompletedProcess([],0,'/org/freedesktop/ModemManager1/Modem/7'),
                 CompletedProcess([],0,'wwan0mbim0 private'),
                 CompletedProcess([],0,'RM520NGLAAR03A03M4G_04.209.04.209')]
        with patch.dict(scope,mbim=lambda opt:'RM520NGLAAR03A03M4G_04.214.04.214\r\nOK'),patch('subprocess.run',side_effect=replies),patch.object(scope['QmiBridge'],'query',return_value='private'),patch('builtins.print') as out:
            scope['revision_checks']()
            out.assert_any_call('Quectel QGMR:', 'RM520NGLAAR03A03M4G_04.214.04.214')
            out.assert_any_call('ModemManager:', 'RM520NGLAAR03A03M4G_04.209.04.209')
            self.assertNotIn('private',str(out.call_args_list))

    def test_vendor(self):
        scope=main.__globals__
        fake=unittest.mock.Mock(side_effect=['+CCHO: 2','+CGLA: 14,"BF2D02A0009000"','OK'])
        with patch.dict(scope,current_slot=lambda:'1',env={'LPAC_APDU':'quectel'},mbim=fake):
            self.assertEqual(scope['run']('list'),[])
            self.assertEqual(fake.call_args_list[1].args[0],'--quectel-set-command=at,AT+CGLA=2,16,"82E2910003BF2D00"')
            fake.assert_called_with('--quectel-set-command=at,AT+CCHC=2')

    def test_redaction(self):
        scope=main.__globals__
        eid='89'+'7'*30
        with patch.dict(scope,mbim=unittest.mock.Mock(side_effect=['+QESIM: "lpa_enable",0',eid])),patch('builtins.print') as out:
            scope['vendor_status']()
            self.assertIn('redacted',str(out.call_args_list))
            self.assertNotIn(eid,str(out.call_args_list))

    def test_manager(self):
        scope=main.__globals__
        for answer in ('','TEST'):
            at=unittest.mock.Mock(side_effect=['+QESIM: "profile_brief",0','+QESIM: "lpa_enable",1','OK','+QESIM: "lpa_enable",0','OK','+QESIM: "lpa_enable",1'])
            with patch.dict(scope,env={},vendor_at=at,run=unittest.mock.Mock(side_effect=SystemExit('failed'))),patch('builtins.input',return_value=answer):
                scope['manager_probe']()
            self.assertEqual(at.call_count,6 if answer else 2)
            if answer:
                self.assertEqual(at.call_args_list[-2].args[0],'AT+QESIM="lpa_enable",1')

    def test_interrupted(self):
        scope=main.__globals__
        setter=unittest.mock.Mock()
        with patch.dict(scope,env={},vendor_at=lambda cmd:'',lpa_flag=lambda:'1',set_lpa=setter,run=unittest.mock.Mock(side_effect=KeyboardInterrupt)),patch('builtins.input',return_value='TEST'),self.assertRaises(KeyboardInterrupt):
            scope['manager_probe']()
        self.assertEqual([c.args[0] for c in setter.call_args_list],['0','1'])

    def test_native(self):
        scope=main.__globals__
        at=unittest.mock.Mock(side_effect=['+QESIM: "profile_brief",1','+QESIM: "profile_detail",8912345678901234567F,0,"One","Carrier","Test",2'])
        with patch.dict(scope,vendor_at=at):
            self.assertEqual(scope['native_profiles']()[0]['profileNickname'],'One')

    def test_csim(self):
        scope=main.__globals__
        for status in ('9000','6A82'):
            replies=['029000',status]+(['BF2D02A0009000'] if status=='9000' else [])+['9000']
            fake=unittest.mock.Mock(side_effect=[f'+CSIM: {len(r)},"{r}"' for r in replies])
            with patch.dict(scope,current_slot=lambda:'1',env={'LPAC_APDU':'csim'},vendor_at=fake):
                if status=='9000':
                    self.assertEqual(scope['run']('list'),[])
                else:
                    with self.assertRaises(SystemExit):
                        scope['run']('list')
                fake.assert_called_with('AT+CSIM=10,"0070800200"')

    def test_exclusive(self):
        scope=main.__globals__
        for response in ('','RESET'):
            for final in ([],SystemExit('failed')):
                modes=['disabled','enabled','enabled','disabled']
                calls=[]
                def fake(option):
                    calls.append(option)
                    if 'query' in option:
                        return 'pass through action: '+modes.pop(0)
                with patch.dict(scope,current_slot=lambda:'1',env={},mbim=fake,run=unittest.mock.Mock(side_effect=[SystemExit('6999'),final])),patch('time.sleep'),patch('builtins.input',return_value=response):
                    if response and isinstance(final,SystemExit):
                        with self.assertRaises(SystemExit):
                            scope['exclusive_test']()
                    else:
                        scope['exclusive_test']()
                self.assertEqual([c for c in calls if 'set-uicc' in c],['--ms-set-uicc-reset=enable','--ms-set-uicc-reset=disable'] if response else [])

    def test_no_reset_on_success(self):
        scope=main.__globals__
        fake=unittest.mock.Mock()
        with patch.dict(scope,current_slot=lambda:'1',env={},mbim=fake,run=lambda action:[]),patch('time.sleep'):
            scope['exclusive_test']()
            fake.assert_not_called()

    def test_get_response(self):
        scope=main.__globals__
        for select,more,success in [(0x7461,0x0561,144),(144,0x0561,144),(0x9000,0x6105,0x9000)]:
            fake=unittest.mock.Mock(side_effect=[f'status: {select}\nchannel: 1',
                f'status: {more}\nresponse: none',f'status: {success}\nresponse: BF:2D:02:A0:00',''])
            with patch.dict(scope,mbim=fake,current_slot=lambda:'1',env={'LPAC_APDU':'mbim'}):
                self.assertEqual(scope['run']('list'),[])
            self.assertIn('classbyte-type=inter-industry,command=01c0000005',fake.call_args_list[2].args[0])

    def test_exclusive_guard(self):
        scope=main.__globals__
        restore=unittest.mock.Mock()
        secret=unittest.mock.Mock()
        with patch.dict(scope,current_slot=lambda:'1',env={},passthrough_state=lambda:'disabled',
                        reset_mode=unittest.mock.Mock(),restore_modem=restore,secret=secret,
                        run=unittest.mock.Mock(side_effect=SystemExit('failed'))),patch('time.sleep'),patch('builtins.input',return_value='RESET'),self.assertRaises(SystemExit):
            scope['exclusive_test']('install')
        secret.assert_not_called()
        restore.assert_called_once()

    def test_keep_slot(self):
        scope=main.__globals__
        for choice in ['USE','']:
            mapper=unittest.mock.Mock()
            with patch.dict(scope,current_slot=unittest.mock.Mock(side_effect=['0','1']),mbim=lambda opt:'state-active-esim',map_and_verify=mapper,exclusive_test=lambda action:True),patch('builtins.input',side_effect=['SWITCH',choice]):
                scope['probe'](exclusive='enable')
            self.assertEqual([c.args[0] for c in mapper.call_args_list],['1'] if choice else ['1','0'])

    def test_unverified_install(self):
        with self.assertRaisesRegex(SystemExit,'No new profile'):
            self.exercise('install',['INSTALL'],[reply([]),reply(None),reply([])])

unittest.main()
