import sys, numpy as np, cv2
# Crop of Teddy from a group photo Wren sent (Dec 18): covers the edge of the person beside him, then corrects the pink arena light.
# Usage: python3 tools/teddy-about-photo.py original.jpg images/teddy-about.jpg (needs opencv-python-headless)
from PIL import Image, ImageOps, ImageEnhance, ImageFilter, ImageDraw
src, out = sys.argv[1], sys.argv[2]
im = ImageOps.exif_transpose(Image.open(src)).convert('RGB')
# cover the edge of the person beside Teddy, then inpaint it
mask = Image.new('L', im.size, 0)
ImageDraw.Draw(mask).polygon([(400,350),(393,360),(378,385),(366,408),(358,432),(352,450),(318,458),(312,500),(420,500),(420,350)], fill=255)
arr = np.asarray(im).copy()
navy = np.median(arr[465:492, 200:260].reshape(-1,3), axis=0)
arr[500:, :] = navy; arr[355:, 420:] = navy        # outside the crop: dark, so the fill borrows shirt tones
im = Image.fromarray(arr)
a = cv2.cvtColor(np.asarray(im), cv2.COLOR_RGB2BGR)
m = np.asarray(mask.filter(ImageFilter.MaxFilter(5)))
a = cv2.inpaint(a, m, 15, cv2.INPAINT_TELEA)
im = Image.fromarray(cv2.cvtColor(a, cv2.COLOR_BGR2RGB))
c = im.crop((112, 138, 396, 493))   # 284 x 355, 4:5
x = np.asarray(c).astype(float)
mu = x.reshape(-1,3).mean(0); g = mu.mean()
x = x * (1 + 0.55*(g/mu - 1))          # pull back the pink arena light
x = 255*((x/255).clip(0,1)**0.82)      # lift shadows
c = Image.fromarray(x.clip(0,255).astype('uint8'))
c = ImageEnhance.Contrast(c).enhance(1.06)
c = ImageEnhance.Color(c).enhance(0.95)
c = c.resize((800,1000), Image.LANCZOS).filter(ImageFilter.UnsharpMask(2,55,2))
c.save(out, quality=88, optimize=True, progressive=True)
