# stage 5: game maps at S²: g_base, g_normal, g_orm (R occlusion, G roughness, B metal). python h_maps.py work/NAME/tex/ S
import sys, numpy as np
from PIL import Image
T = sys.argv[1]; S = int(sys.argv[2])
L = lambda f, m='RGB': np.asarray(Image.open(T + f).convert(m).resize((S, S), Image.LANCZOS), np.float32) / 255
base = L('m_base.png')
orm = np.stack([L('m_ao.png', 'L'), L('m_rough.png', 'L'), L('m_metal.png', 'L')], -1)
save = lambda a, f: Image.fromarray((np.clip(a, 0, 1) * 255 + 0.5).astype(np.uint8)).save(T + f)
save(base, 'g_base.png'); save(orm, 'g_orm.png')
Image.open(T + 'm_normal.png').convert('RGB').resize((S, S), Image.LANCZOS).save(T + 'g_normal.png')
print('maps ok')
