import sys, numpy as np, cv2
from PIL import Image, ImageOps
# Straightens a painting photographed at an angle on a wall (Under the Old Oak, Dec 24 photo).
# Usage: python3 tools/flatten-photo.py photo.jpg out.jpg  (edit the four corner points q first; needs opencv-python-headless)
src, out = sys.argv[1], sys.argv[2]
im = np.asarray(ImageOps.exif_transpose(Image.open(src)).convert('RGB'))
# corners of the canvas in Wren's photo (TL, TR, BR, BL), pulled in 4 px to drop the edge
q = np.float32([(515,349),(1581,367),(1587,1230),(488,1230)])
W, H = 2000, 1600
M = cv2.getPerspectiveTransform(q, np.float32([(0,0),(W,0),(W,H),(0,H)]))
flat = cv2.warpPerspective(im, M, (W,H), flags=cv2.INTER_CUBIC)
Image.fromarray(flat).save(out, quality=95)
