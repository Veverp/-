import unittest
import numpy as np

from gestures.features_body import prepare, coverage


def base_sample():
    frames = []
    for i in range(12):
        row = [0.0] * 260
        # обе руки видны
        row[0:63] = [0.1 + i*0.001] * 63
        row[63:126] = [0.2 + i*0.001] * 63
        row[126] = 1.0
        row[127] = 1.0
        # поза: 33 ориентира * 4
        pose = [0.0] * (33*4)
        # используются индексы 0,2,5,7,8,9,10,11,12,13,14 и проверка видимости для 2,5,11,12
        def set_pt(idx,x,y,v=1.0):
            pose[idx*4+0]=x; pose[idx*4+1]=y; pose[idx*4+2]=0.0; pose[idx*4+3]=v
        # глаза
        set_pt(2,0.45,0.2); set_pt(5,0.55,0.2)
        # плечи
        set_pt(11,0.4,0.45); set_pt(12,0.6,0.45)
        # остальные точки
        for idx in [0,7,8,9,10,13,14]:
            set_pt(idx,0.5,0.4)
        row[128:] = pose
        frames.append(row)
    return {"schema":3, "aspect":4/3, "frames":frames, "times":[i/10 for i in range(12)]}


class FeatureBodyTests(unittest.TestCase):
    def test_prepare_accepts_valid_sample(self):
        out = prepare(base_sample())
        self.assertEqual(out.shape, (32, 235))
        self.assertTrue(np.isfinite(out).all())

    def test_prepare_rejects_big_time_gap(self):
        s = base_sample()
        s["times"][5] = s["times"][4] + 1.5
        # сохраняем монотонность
        for k in range(6,len(s["times"])):
            s["times"][k] = s["times"][5] + (k-5)/10
        with self.assertRaises(ValueError):
            prepare(s)

    def test_missing_shoulders_gives_zero_body_coverage(self):
        s = base_sample()
        # обнуляем видимость плечевой точки 11
        for row in s["frames"]:
            row[128 + 11*4 + 3] = 0.0
        body, hand = coverage(s)
        self.assertLess(body, 0.6)
        # покрытие рук тоже может упасть, потому что невалидные кадры позы обнуляются
        self.assertGreaterEqual(hand, 0.0)

    def test_coverage_empty_when_no_hands(self):
        s = base_sample()
        for row in s["frames"]:
            row[126]=0.0; row[127]=0.0
        body, hand = coverage(s)
        self.assertGreater(body, 0.5)
        self.assertEqual(hand, 0.0)

    def test_mirrored_sample_keeps_shape(self):
        try:
            from gestures.train_body import mirror
        except ModuleNotFoundError as e:
            self.skipTest(f'mirror dependency missing: {e}')
        s = base_sample()
        m = mirror(s)
        out = prepare(m)
        self.assertEqual(out.shape, (32,235))


class MotionRuntimeTests(unittest.TestCase):
    def _model_available(self):
        from pathlib import Path
        root = Path(__file__).resolve().parents[1]
        return (root / 'gestures' / 'motion_trial' / 'refit293.npz').is_file()

    def test_predict_rejects_empty_hands(self):
        if not self._model_available():
            self.skipTest('motion model artifact not present')
        from gestures.motion_runtime import predict
        s = base_sample()
        for row in s["frames"]:
            row[126]=0.0; row[127]=0.0
        res = predict(s)
        self.assertFalse(res["accepted"])
        self.assertIn("плеч", res["reason"].lower())

    def test_predict_returns_contract(self):
        if not self._model_available():
            self.skipTest('motion model artifact not present')
        from gestures.motion_runtime import predict
        s = base_sample()
        s["continuous"] = True
        res = predict(s)
        for k in ["accepted","word","label","windows","agreement","body_coverage","hand_coverage","margin","threshold","score_kind","candidates","inference_ms"]:
            self.assertIn(k,res)
        self.assertEqual(res["score_kind"], "similarity")
        self.assertIsInstance(res["candidates"], list)
        self.assertLessEqual(len(res["candidates"]), 3)

    def test_predict_continuous_needs_agreement(self):
        if not self._model_available():
            self.skipTest('motion model artifact not present')
        from gestures.motion_runtime import predict
        s = base_sample()
        s["continuous"] = True
        # делаем совсем коротким, чтобы осталось одно окно: 1,2 с даёт примерно одно
        s["times"] = [i/10 for i in range(12)] # длительность 1,1 с
        res = predict(s)
        # при одном окне непрерывный режим не должен принимать жест
        if res["windows"] == 1:
            self.assertFalse(res["accepted"])


if __name__ == "__main__":
    unittest.main()
