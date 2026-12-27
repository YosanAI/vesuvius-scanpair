"""Read a paired crop and its native coordinates offline. No network or writes."""

from __future__ import annotations

import numpy as np

from scanpair import A, B, points
from scanpair.pair import demo
from scanpair.trace import locate


def main():
    pair = demo()
    segment = pair.metadata["segment"]
    sample = pair.probe(1663, 2139, 15)
    print("Full-raster sample", sample)
    assert (sample["A"], sample["B"], sample["support"]) == (132, 138, 3)

    # Custom crops can start at a nonzero layer. Convert to an array index first.
    k = sample["layer"] - pair.metadata["layers"][0]
    common = pair.common[k]
    print("Paired pixels in this layer", int(common.sum()))
    for name, image in zip(("A", "B"), pair.images[:, k], strict=True):
        print(name, "supported mean", round(float(image[common].mean()), 3))

    probe = locate(pair.transferred, segment, 1663, 2139, 15)
    print("B native XYZ", np.round(probe["xyz"], 6))
    # This inversion is geometric. It does not certify the signal at the result.
    a, calibrated = points([probe["xyz"]], B, A)
    print("Inverse point in A", a[0].round(6), "inside fitted height", bool(calibrated[0]))
    print(pair.metadata["credit"], pair.metadata["license"])


if __name__ == "__main__":
    main()
