import unittest
import numpy as np
from gestures.features_body import prepare,coverage

def recording():
    frames=np.zeros((24,260),dtype=np.float32)
    hand=np.zeros((24,21,3));hand[:,:,0]=np.linspace(.35,.5,21);hand[:,:,1]=np.linspace(.45,.6,21);hand[:,:,2]=np.linspace(0,-.02,21)
    frames[:,:63]=hand.reshape(-1,63);frames[:,126]=1
    pose=frames[:,128:].reshape(-1,33,4);pose[:,:,3]=1
    pose[:,2,:2]=[.45,.25];pose[:,5,:2]=[.55,.25];pose[:,11,:2]=[.35,.45];pose[:,12,:2]=[.65,.45]
    return {'schema':3,'aspect':4/3,'frames':frames.tolist(),'times':np.linspace(0,2.5,24).tolist()}

class BodyFeatureTests(unittest.TestCase):
    def test_translation_and_scale_invariance(self):
        sample=recording();expected=prepare(sample);frames=np.array(sample['frames'])
        hands=frames[:,:126].reshape(-1,2,21,3);hands[:,:,:,:2]=hands[:,:,:,:2]*.8+[.1,.05];hands[:,:,:,2]*=.8
        pose=frames[:,128:].reshape(-1,33,4);pose[:,:,:2]=pose[:,:,:2]*.8+[.1,.05]
        actual=prepare({**sample,'frames':frames.tolist()})
        np.testing.assert_allclose(actual,expected,atol=2e-5)

    def test_z_origins_do_not_mix(self):
        sample=recording();frames=np.array(sample['frames']);pose=frames[:,128:].reshape(-1,33,4);pose[:,:,2]+=3
        np.testing.assert_allclose(prepare(sample),prepare({**sample,'frames':frames.tolist()}),atol=1e-6)

    def test_in_plane_rotation_invariance(self):
        sample=recording();frames=np.array(sample['frames']);aspect=sample['aspect']
        theta=.15;rotation=np.array([[np.cos(theta),-np.sin(theta)],[np.sin(theta),np.cos(theta)]])
        for values in [frames[:,:126].reshape(-1,2,21,3),frames[:,128:].reshape(-1,33,4)]:
            xy=values[...,:2].copy();xy[...,0]*=aspect;xy=xy@rotation.T;xy[...,0]/=aspect;values[...,:2]=xy
        np.testing.assert_allclose(prepare(sample),prepare({**sample,'frames':frames.tolist()}),atol=2e-5)

    def test_anchor_loss(self):
        sample=recording();self.assertEqual(prepare(sample).shape,(32,235));self.assertEqual(coverage(sample),(1.,1.))
        frames=np.array(sample['frames']);frames[:,128:].reshape(-1,33,4)[:,2,3]=0
        lost={**sample,'frames':frames.tolist()};self.assertEqual(coverage(lost),(0.,0.));self.assertTrue(np.all(prepare(lost)==0))

if __name__=='__main__':unittest.main()
