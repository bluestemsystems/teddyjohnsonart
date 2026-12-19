import sys, numpy as np, cv2
# Crop of Teddy from a group photo Wren sent (Dec 18-19): covers the edge of the person beside him, then corrects the pink arena light.
# Usage: python3 tools/teddy-about-photo.py original.jpg images/teddy-about.jpg (needs opencv-python-headless)
# Coordinates are measured on the 768 px wide copy and scaled to the original's size.
from PIL import Image, ImageOps, ImageEnhance, ImageFilter, ImageDraw
src, out = sys.argv[1], sys.argv[2]
im = ImageOps.exif_transpose(Image.open(src)).convert('RGB')
k = im.width / 768
S = lambda *v: tuple(int(round(t * k)) for t in v)
small = im.resize((768, round(im.height / k)), Image.LANCZOS) if k > 1.5 else im
# 1) find the fill on a small copy (inpaint is slow and blotchy at full size)
mask = Image.new('L', small.size, 0)
poly = [(400,350),(393,360),(378,385),(366,408),(358,432),(352,450),(318,458),(312,500),(420,500),(420,350)]
ImageDraw.Draw(mask).polygon(poly, fill=255)
arr = np.asarray(small).copy()
navy = np.median(arr[465:492, 200:260].reshape(-1,3), axis=0)
arr[500:, :] = navy; arr[355:, 420:] = navy   # outside the crop: dark, so the fill borrows shirt tones
a = cv2.cvtColor(arr, cv2.COLOR_RGB2BGR)
m = np.asarray(mask.filter(ImageFilter.MaxFilter(5)))
a = cv2.inpaint(a, m, 15, cv2.INPAINT_TELEA)
fill = Image.fromarray(cv2.cvtColor(a, cv2.COLOR_BGR2RGB)).resize(im.size, Image.BICUBIC)
# 2) paste the fill into the full-size photo with a soft edge
big = Image.new('L', im.size, 0)
ImageDraw.Draw(big).polygon([S(*p) for p in poly], fill=255)
big = big.filter(ImageFilter.MaxFilter(2 * int(3 * k) + 1)).filter(ImageFilter.GaussianBlur(2 * k))
grain = Image.effect_noise(im.size, 6).convert('RGB')
fill = Image.blend(fill, Image.merge('RGB', [grain.split()[0]] * 3), 0.04)
im = Image.composite(fill, im, big)
c = im.crop(S(112, 138, 396, 493))            # 4:5
x = np.asarray(c).astype(float)
mu = x.reshape(-1,3).mean(0); g = mu.mean()
x = x * (1 + 0.55*(g/mu - 1))                 # pull back the pink arena light
x = 255*((x/255).clip(0,1)**0.82)             # lift shadows
c = Image.fromarray(x.clip(0,255).astype('uint8'))
c = ImageEnhance.Contrast(c).enhance(1.06)
c = ImageEnhance.Color(c).enhance(0.95)
w = min(1200, c.width)
c = c.resize((w, w * 5 // 4), Image.LANCZOS).filter(ImageFilter.UnsharpMask(1.2, 40, 2))
c.save(out, quality=86, optimize=True, progressive=True)
print(c.size)
