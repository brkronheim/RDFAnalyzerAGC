"""Integrated AGC selection, permutation ordering, feature and winner contracts."""
import importlib.util
from pathlib import Path
import unittest
import numpy as np

HERE=Path(__file__).resolve().parents[1]/'integrated'
spec=importlib.util.spec_from_file_location('agc_integrated_kernels',HERE/'kernels.py')
kernels=importlib.util.module_from_spec(spec);spec.loader.exec_module(kernels)
spec=importlib.util.spec_from_file_location('agc_systematic_kernels',HERE/'systematic_kernels.py')
systematics=importlib.util.module_from_spec(spec);spec.loader.exec_module(systematics)


class IntegratedKernelTests(unittest.TestCase):
    def inputs(self,n=4):
        jet=lambda values:np.asarray(values,dtype='float32')
        empty=np.empty(0,dtype='float32')
        return [jet(np.arange(n)*10+40),jet(np.zeros(n)),jet(np.arange(n)*.2),jet(np.full(n,5)),
                jet([.9,.9]+[.1]*(n-2)),jet(np.arange(n)*.1),np.full(n,4,dtype='int32'),
                jet([35]),jet([0]),jet([-.5]),jet([.001]),np.array([4],dtype='int32'),jet([0]),
                empty,empty,empty,empty,np.empty(0,dtype='bool'),empty,empty]

    def test_ordered_permutations_and_six_jet_cap(self):
        for n,rows in ((4,12),(5,60),(6,180),(9,180)):
            args=self.inputs(n)
            result=kernels.features(*args).reshape(-1,20)
            self.assertEqual(result.shape,(rows,20))
            self.assertEqual(result.dtype,np.float32)
            # Upstream retains second exchange-equivalent W ordering.
            np.testing.assert_array_equal(result[0,8:12],[50,40,60,70])
            np.testing.assert_array_equal(result[1,8:12],[50,40,70,60] if n==4 else [50,40,60,80])
            self.assertTrue(np.isfinite(result).all())

    def test_acceptance_uses_all_selected_jets_before_the_cap(self):
        args=self.inputs(8)
        args[4][:]=.1;args[4][6:]=.9
        self.assertEqual(len(kernels.features(*args)),180*20)

    def test_thresholds_and_rejected_events(self):
        for column,index,value in ((0,0,30),(1,0,np.float32(2.4)),(6,0,2),(7,0,30),(8,0,np.float32(2.1)),
                                   (11,0,3),(12,0,4),(4,0,.5)):
            args=self.inputs();args[column][index]=value
            self.assertEqual(len(kernels.features(*args)),0,(column,index,value))
        args=self.inputs();args[0][0]=np.nan
        self.assertEqual(len(kernels.features(*args)),0)

    def test_unwrapped_phi_and_first_maximum(self):
        self.assertAlmostEqual(kernels.delta_r(0,3.1,0,-3.1),6.2)
        values=np.arange(60,dtype='float32')
        scores=np.array([.5,.9,.9],dtype='float32')
        np.testing.assert_array_equal(kernels.winning_features(values,scores),values[20:40])
        with self.assertRaises(ValueError):kernels.winning_features(values,scores[:1])
        even=np.array([.25],dtype='float32');odd=np.array([.75],dtype='float32')
        np.testing.assert_array_equal(kernels.choose_scores(even,odd,2),odd)
        np.testing.assert_array_equal(kernels.choose_scores(even,odd,3),even)

    def test_shape_migrations_and_resolution_replay(self):
        args=self.inputs()
        args[0][0]=np.float32(29.5)
        self.assertEqual(len(kernels.features(*args)),0)
        args[0]=systematics.scale_pt(args[0])
        self.assertEqual(len(kernels.features(*args)),12*20)
        # Jet pT scale reproduces float32 multiplication before promotion.
        raw=np.array([29.5,30.,700.123],dtype='float32')
        np.testing.assert_array_equal(systematics.scale_pt(raw),(raw*np.float32(1.03)).astype('float64'))
        with np.errstate(over='ignore'):
            first=systematics.resolution_pt(raw,np.uint64(123456789),np.uint32(42),np.uint32(7))
            repeated=systematics.resolution_pt(raw,np.uint64(123456789),np.uint32(42),np.uint32(7))
            other=systematics.resolution_pt(raw,np.uint64(123456790),np.uint32(42),np.uint32(7))
        np.testing.assert_array_equal(first,repeated)
        self.assertFalse(np.array_equal(first,other))
        self.assertTrue(np.isfinite(first).all())
        self.assertEqual(first.dtype,np.float64)

    def test_weight_inputs_preserve_jet_order_and_signed_weights(self):
        pts=np.array([19.,90.,45.,701.,60.,100.],dtype='float32')
        eta=np.array([0.,0.,0.,0.,0.,2.5],dtype='float32')
        ids=np.full(6,4,dtype='int32')
        chosen=systematics.selected_weight_pts(pts,eta,ids)
        np.testing.assert_array_equal(chosen,[90.,45.,701.,60.])
        # Down prescription can be negative. It must not be clipped or abs'd.
        weights=1.-chosen*.075/50.
        self.assertLess(weights[2],0.)
        self.assertTrue(np.all(weights*weights>=0.))

    def test_reconstruction_uses_all_jets_and_independent_cartesian_oracle(self):
        import itertools
        args=self.inputs(7);args[0][-1]=1000.
        pt,eta,phi,mass,btag,_,ids=args[:7]
        result=kernels.reconstruct(pt,eta,phi,mass,btag,ids)
        vectors=[]
        for p,e,f,m in zip(pt.astype('float64'),eta.astype('float64'),phi.astype('float64'),mass.astype('float64')):
            px,py,pz=p*np.cos(f),p*np.sin(f),p*np.sinh(e)
            vectors.append(np.array([px,py,pz,np.sqrt(px*px+py*py+pz*pz+m*m)]))
        candidates=[]
        for indices in itertools.combinations(range(7),3):
            if max(btag[list(indices)])<=.5:continue
            summed=sum((vectors[i] for i in indices),np.zeros(4))
            transverse=np.hypot(summed[0],summed[1])
            invariant=np.sqrt(summed[3]**2-np.sum(summed[:3]**2))
            candidates.append((transverse,invariant,indices))
        expected=max(candidates,key=lambda item:item[0])
        self.assertIn(6,expected[2],'the uncapped reconstruction must use the seventh jet')
        np.testing.assert_allclose(result,[1.,expected[1]],rtol=2e-12)
        btag[1]=.1
        np.testing.assert_allclose(kernels.reconstruct(pt,eta,phi,mass,btag,ids),[0.,np.sum(pt.astype('float64'))])
        btag[0]=.1
        self.assertEqual(kernels.reconstruct(pt,eta,phi,mass,btag,ids)[0],-1.)


if __name__=='__main__':unittest.main()
