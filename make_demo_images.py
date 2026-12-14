"""Crée des slides de démonstration dans images/ (pour tester sans vraies images)."""
import os

from PIL import Image, ImageDraw, ImageFont

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
IMAGES_DIR = os.path.join(BASE_DIR, "images")

SLIDES = [
    ("Résumé Tech & IA", "Le point du jour", (30, 41, 59)),
    ("Baisse des prix", "Meta · Microsoft · Cohere", (20, 83, 45)),
    ("Nano Banana 3", "Édition d'images par calques", (124, 45, 18)),
]


def font(size):
    for path in ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
                 "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"):
        if os.path.exists(path):
            return ImageFont.truetype(path, size)
    return ImageFont.load_default()


def main():
    os.makedirs(IMAGES_DIR, exist_ok=True)
    for i, (title, subtitle, color) in enumerate(SLIDES, start=1):
        img = Image.new("RGB", (1280, 720), color)
        d = ImageDraw.Draw(img)
        d.text((640, 320), title, font=font(72), fill="white", anchor="mm")
        d.text((640, 420), subtitle, font=font(36), fill=(220, 220, 220), anchor="mm")
        path = os.path.join(IMAGES_DIR, f"slide{i}.png")
        img.save(path)
        print("créé :", path)


if __name__ == "__main__":
    main()
