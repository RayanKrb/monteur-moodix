"""make_lut_ectoplasma.py — LUT 3D .cube « Ectoplasma film » (look pellicule rétro 80s pour la série Ectoplasma).

Contraste doux en S, noirs relevés façon pellicule (pas de noir numérique), hautes lumières adoucies et dorées,
ombres froides bleu nuit, violet d'Ectoplasma et rouge de ses yeux protégés (+), le reste un peu désaturé.
Usage : python make_lut_ectoplasma.py <sortie.cube> [force=1.0]
"""
import colorsys, sys

N = 33

def smooth(x):
    return x * x * (3 - 2 * x)

def look(r, g, b, k=1.0):
    r, g, b = (c + (smooth(c) - c) * 0.25 * k for c in (r, g, b))           # S doux
    r, g, b = (0.035 * k + c * (1 - 0.035 * k - 0.03 * k) for c in (r, g, b))  # noirs relevés, blancs adoucis
    L = 0.2126 * r + 0.7152 * g + 0.0722 * b
    s, hl = (1 - L) ** 3, L ** 2
    r += (-0.018 * s + 0.030 * hl) * k                                        # ombres froides, lumières dorées
    g += (0.002 * s + 0.014 * hl) * k
    b += (0.032 * s - 0.028 * hl) * k
    r, g, b = (min(1.0, max(0.0, c)) for c in (r, g, b))
    h, l, sat = colorsys.rgb_to_hls(r, g, b)
    red = max(0.0, 1 - min(h, 1 - h) / 0.07)
    vio = max(0.0, 1 - abs(h - 0.78) / 0.09)
    keep = max(red, vio)
    sat *= 1 + (0.12 * keep - 0.10 * (1 - keep)) * k
    r, g, b = colorsys.hls_to_rgb(h, l, min(1.0, max(0.0, sat)))
    return [min(1.0, max(0.0, c)) for c in (r, g, b)]

def write(out, k=1.0):
    with open(out, "w", encoding="ascii") as f:
        f.write('TITLE "ectoplasma film"\n')
        f.write(f"LUT_3D_SIZE {N}\n")
        for bi in range(N):
            for gi in range(N):
                for ri in range(N):
                    v = look(ri / (N - 1), gi / (N - 1), bi / (N - 1), k)
                    f.write(f"{v[0]:.6f} {v[1]:.6f} {v[2]:.6f}\n")

if __name__ == "__main__":
    write(sys.argv[1], float(sys.argv[2]) if len(sys.argv) > 2 else 1.0)
    print("OK", sys.argv[1])
