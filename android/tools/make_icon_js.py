"""Turns the Lucide SVG icons the app uses into one small JS module (icons.js)."""
import os, re, sys, json
src, out = sys.argv[1], sys.argv[2]
NAMES = """menu undo-2 redo-2 layers palette save move brush eraser paint-bucket pipette wand-sparkles sparkles type crop
hand square-dashed circle-dashed lasso pentagon film play square plus trash-2 eye eye-off chevron-up chevron-down lock
lock-open copy scissors share-2 image x check image-plus folder-open download clipboard-paste chevron-left chevron-right
arrow-left-right flip-horizontal-2 flip-vertical-2 rotate-cw rotate-ccw maximize zoom-in zoom-out camera video
sliders-horizontal merge blend ellipsis-vertical droplet circle-help info repeat skip-back step-back step-forward
bold italic underline align-left align-center align-right replace pencil square-plus files file-down swatch-book
clapperboard list arrow-up arrow-down scaling wand stamp music audio-lines volume-1 volume-2 volume-x
grip-vertical folder-clock trending-up trending-down repeat""".split()
icons = {}
for n in NAMES:
    svg = open(os.path.join(src, n + ".svg")).read()
    inner = re.search(r"<svg[^>]*>(.*)</svg>", svg, re.S).group(1)
    icons[n] = re.sub(r"\s+", " ", inner).strip()
js = ("// Icons from Lucide (ISC license, https://lucide.dev)\n"
      "const P = " + json.dumps(icons, indent=0) + ";\n"
      "export function icon(name, cls = '') {\n"
      "  return `<svg class=\"ic ${cls}\" viewBox=\"0 0 24 24\" fill=\"none\" stroke=\"currentColor\" stroke-width=\"2\" "
      "stroke-linecap=\"round\" stroke-linejoin=\"round\" aria-hidden=\"true\">${P[name] || ''}</svg>`;\n}\n")
open(out, "w").write(js)
print("icons.js:", len(icons), "icons")
