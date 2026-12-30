"""
fast_text.py — find the text on a plan faster, with the same results.

Reading a plan's labels has two steps: find where the text is, then read each
piece. Finding it took ~95% of the time. This runs EasyOCR's own text-finding
model, at the same full detail, in ONNX Runtime instead of PyTorch: 2-4x faster
on a Mac, with the same labels.

The converted model is made once, from the weights EasyOCR already has, and kept
in ml/weights/. It is only kept if its answers match the original's. If anything
here fails, EasyOCR carries on as before, only slower.
"""
import os

import numpy as np
import torch

MODEL_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                          "ml", "weights", "text_finder.onnx")
_MAX_DIFFERENCE = 1e-3     # scores run from 0 to 1


class _ScoresOnly(torch.nn.Module):
    """The model also returns features that EasyOCR does not use."""

    def __init__(self, net):
        super().__init__()
        self.net = net

    def forward(self, x):
        return self.net(x)[0]


class _OnnxDetector(torch.nn.Module):
    """Stands in for EasyOCR's detector: same input, same output."""

    def __init__(self, session):
        super().__init__()
        self.session = session

    def forward(self, x):
        return torch.from_numpy(self.session.run(None, {"image": x.cpu().numpy()})[0]), None


def _open(path):
    import onnxruntime
    options = onnxruntime.SessionOptions()
    options.intra_op_num_threads = torch.get_num_threads()
    options.enable_cpu_mem_arena = False       # give memory back after each plan
    return onnxruntime.InferenceSession(path, options, providers=["CPUExecutionProvider"])


def _convert(net, path):
    """Write the model to `path`, only if it gives the same scores as `net`."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    part = f"{path}.{os.getpid()}.part"
    scores = _ScoresOnly(net).eval()
    try:
        torch.onnx.export(
            scores, torch.zeros(1, 3, 320, 448), part, dynamo=False, opset_version=17,
            input_names=["image"], output_names=["scores"],
            dynamic_axes={"image": {2: "h", 3: "w"}, "scores": {1: "h", 2: "w"}},
        )
        # A different size from the one above, to be sure that any size works.
        sample = torch.from_numpy(
            np.random.default_rng(0).normal(size=(1, 3, 256, 384)).astype("float32"))
        with torch.no_grad():
            expected = scores(sample).numpy()
        got = _open(part).run(None, {"image": sample.numpy()})[0]
        difference = float(np.abs(got - expected).max())
        if difference > _MAX_DIFFERENCE:
            raise ValueError(f"converted model differs by {difference:.4f}")
        os.replace(part, path)
    finally:
        if os.path.exists(part):
            os.remove(part)


def speed_up(reader, path=MODEL_PATH) -> bool:
    """Give an EasyOCR reader the faster text finder. True if it is in use."""
    try:
        if not os.path.exists(path):
            net = reader.detector
            _convert(getattr(net, "module", net), path)
        reader.detector = _OnnxDetector(_open(path))
        return True
    except Exception as exc:                   # slower, but everything still works
        print(f"[text] faster text finder not used: {exc}")
        return False
