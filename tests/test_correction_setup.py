"""The optional AGC batch preserves nuisance/column contracts and shape inputs."""
from pathlib import Path
import os
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest

AGC=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(AGC/'integrated'))
from systematic_setup import setup


class RecordingAnalysis:
    def __init__(self,booking,process='ttbar',mode='all'):
        self.config=SimpleNamespace(options={'agcNormalization':'2.5','agcCorrections':'payload.json',
            'agcCorrectionBooking':booking,'agcProcess':process,'agcMlSystematicMode':mode})
        self.calls=[];self.corrections=[];self.batches=0
        self.native=SimpleNamespace(AddPlugin=self.plugin,registerCorrection=self.register,
                                    applyCorrection=self.apply)

    def plugin(self,*args):self.calls.append(('plugin',args))
    def register(self,*args):self.calls.append(('register',args))
    def apply(self,role,name,args,inputs,output):
        self.corrections.append((role,name,args,inputs,output))
    def correction_batch(self,role,name,arguments,*,inputs,outputs):
        self.batches+=1
        for args,output in zip(arguments,outputs,strict=True):self.apply(role,name,args,inputs,output)
    def define_numba(self,name,function,inputs,**kwargs):
        self.calls.append(('numba',name,function,inputs,kwargs));return self
    def define_nominal(self,*args):self.calls.append(('define',args));return self
    def register_variation(self,*args):self.calls.append(('variation',args));return self
    def project(self,*args,**kwargs):self.calls.append(('project',args,kwargs));return self


class CorrectionSetupTests(unittest.TestCase):
    def test_batch_preserves_registered_physics_and_exact_correction_inputs(self):
        for process,expected in [('ttbar',4),('wjets',5)]:
            for mode in ('all','weights'):
                with self.subTest(process=process,mode=mode):
                    single=RecordingAnalysis('single',process,mode);batch=RecordingAnalysis('batch',process,mode)
                    self.assertEqual(setup(single),setup(batch))
                    self.assertEqual(single.calls,batch.calls)
                    self.assertEqual(single.corrections,batch.corrections)
                    self.assertEqual(batch.batches,expected)
                    self.assertEqual(single.batches,0)
                    self.assertEqual(len(batch.corrections),2*expected)

    def test_bad_option_fails_before_any_graph_setup_and_shape_only_has_no_corrections(self):
        analysis=RecordingAnalysis('unknown')
        with self.assertRaisesRegex(ValueError,'agcCorrectionBooking'):setup(analysis)
        self.assertEqual(analysis.calls,[])
        for mode in ('nominal','shapes'):
            analysis=RecordingAnalysis('batch',mode=mode);setup(analysis)
            self.assertEqual(analysis.corrections,[]);self.assertEqual(analysis.batches,0)

    def test_ignored_cli_requests_are_rejected_before_input_io(self):
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary)
            cases=[[],['--systematics','--systematic-mode','shapes'],
                   ['--systematics','--backends','core'],
                   ['--systematics','--sample-variation','scaleup']]
            for extra in cases:
                with self.subTest(options=extra):
                    result=subprocess.run([sys.executable,str(AGC/'integrated/compare.py'),
                        '--input-list',str(root/'nonexistent.json'),'--output',str(root/'output'),
                        '--reference',str(root/'upstream'),'--models',str(root/'models'),
                        '--python-correction-booking','batch',*extra],
                        stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,timeout=20,
                        env={**os.environ,'RDF_AGC_ANALYSIS_DIR':str(AGC)})
                    self.assertEqual(result.returncode,2,result.stderr)
                    self.assertIn('batch corrections require',result.stderr)
                    self.assertNotIn('Traceback',result.stderr)
                    self.assertFalse((root/'output').exists())


if __name__=='__main__':unittest.main()
