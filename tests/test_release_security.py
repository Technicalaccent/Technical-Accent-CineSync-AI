"""Local security checks. Trained path is opt-in and never downloads anything."""
import socket
import sys
import tempfile
import threading
from pathlib import Path
from unittest.mock import patch
import numpy as np

from src import hardware, project
from src.enhance_models import Network, Registry


def reject(fn):
    try:
        fn()
    except ValueError:
        return
    raise AssertionError("Invalid input accepted")


def checks(root):
    target = root/"saved.amvs.json"
    target.write_bytes(b"original")
    with patch.object(project,"MAX_PROJECT_BYTES",32):
        reject(lambda:project.write_json(target,{"format":"AMVS","text":"é"*20},True))
    assert target.read_bytes()==b"original" and len(list(root.iterdir()))==1
    with patch.object(hardware,"run",return_value=None):
        for probe in (hardware.gpu,hardware.encoder):
            if hasattr(probe,"cache_clear"):
                probe.cache_clear()
        assert not hardware.gpu() and not hardware.encoder("h264")
    registry=Registry(root)
    reject(lambda:registry.verified("RIFE midpoint",None))
    source=root/"data.onnx"
    source.write_bytes(b"changed")
    row=dict(path=str(source),size=7,sha256="0"*64,names=["a","b"])
    with patch("cv2.dnn.readNetFromONNX",side_effect=AssertionError("parser reached")):
        reject(lambda:Network("RIFE midpoint",row,False))
    project.write_json(registry.file,{"RIFE midpoint":dict(row,size=-1)})
    reject(lambda:registry.verified("RIFE midpoint",None))
    row["backend"]="torch"
    reject(lambda:Network("Real-ESRGAN 4x",row,False))
    import register_learned
    import hashlib
    weights=root/"weights71"
    weights.mkdir()
    (weights/"one.bin").write_bytes(b"local")
    releases={"RIFE midpoint":("one.bin","test",hashlib.sha256(b"local").hexdigest()),
              "GFPGAN face":("absent.bin","test","")}
    with patch.multiple(register_learned,ROOT=root,RELEASES=releases,runtime=lambda:None):
        registry.remove("RIFE midpoint")
        register_learned.register()
        assert set(registry.entries())=={"RIFE midpoint"}
    print("PASS no device, missing model, changed bytes and oversized save")


if __name__=="__main__":
    with tempfile.TemporaryDirectory() as d, patch.object(socket.socket,"connect",side_effect=AssertionError("network")):
        checks(Path(d))
