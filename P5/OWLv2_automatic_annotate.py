import argparse
import json
import os
import shutil
from datetime import datetime
from pathlib import Path

import torch
from PIL import Image, ImageDraw, ImageFont
from transformers import Owlv2ForObjectDetection, Owlv2Processor

# ==========================================
# CONFIG
# ==========================================

CLASSES = [            # Aquí he ido comentando/descomentando clases, para que fuese más fácil para el modelo, y sólo buscase 1 clase por img
    # "traffic light",
    # "red traffic light",
    # "green traffic light",
    # "yellow traffic light",
    # "stop sign",
    # "yellow warning square",
    "toy",
]

CONFIDENCE_THRESHOLD = 0.01

MODEL_ID = "google/owlv2-large-patch14-ensemble"

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}

CLASS_COLORS = {
    "traffic light":               "#FF3333",
    "red traffic light":           "#FF3333",
    "green traffic light":         "#33FF33",
    "yellow traffic light":        "#FFFF33",
    "stop sign":                   "#FF6600",
    "yellow warning traffic sign": "#FFCC00",
    "toy":         "#3399FF",
}

os.environ["HF_HOME"] = "/mnt/nas_dataset/antonio/.modelos"


# ==========================================
# COCO HELPERS
# ==========================================

def build_coco_skeleton():
    categories = [
        {"id": i, "name": name, "supercategory": "traffic"}
        for i, name in enumerate(CLASSES)
    ]
    return {
        "info": {
            "description": "OWLv2 auto-annotation",
            "date_created": datetime.now().isoformat(),
            "version": "1.0",
        },
        "licenses": [],
        "categories": categories,
        "images": [],
        "annotations": [],
    }


def load_or_create_coco(coco_path: Path):
    """Load existing COCO JSON if present, otherwise create a fresh one."""
    if coco_path.exists():
        with open(coco_path, "r") as f:
            coco = json.load(f)
        image_id      = max((img["id"] for img in coco["images"]),     default=-1) + 1
        annotation_id = max((ann["id"] for ann in coco["annotations"]), default=-1) + 1
        existing_filenames = {img["file_name"] for img in coco["images"]}
        print(f"Loaded existing COCO JSON: {len(coco['images'])} images, "
              f"{len(coco['annotations'])} annotations. "
              f"Continuing from image_id={image_id}, annotation_id={annotation_id}.")
    else:
        coco = build_coco_skeleton()
        image_id = 0
        annotation_id = 0
        existing_filenames = set()

    return coco, image_id, annotation_id, existing_filenames


def get_or_create_category(coco: dict, name: str) -> int:
    """Return the category_id for `name`, creating it if it doesn't exist."""
    for cat in coco["categories"]:
        if cat["name"] == name:
            return cat["id"]
    new_id = max((cat["id"] for cat in coco["categories"]), default=-1) + 1
    coco["categories"].append({"id": new_id, "name": name, "supercategory": "traffic"})
    print(f"  New category added: '{name}' (id={new_id})")
    return new_id


def xywh_from_xyxy(xmin, ymin, xmax, ymax):
    return [xmin, ymin, xmax - xmin, ymax - ymin]


# ==========================================
# MAIN
# ==========================================

def main(input_dir: str, output_dir: str):
    input_path = Path(input_dir)
    output_path = Path(output_dir)
    output_path.mkdir(parents=True, exist_ok=True)

    images_clean = output_path / "images"
    images_clean.mkdir(exist_ok=True)

    images_debug = output_path / "images_debug"
    images_debug.mkdir(exist_ok=True)

    image_files = sorted([
        p for p in input_path.iterdir()
        if p.suffix.lower() in IMAGE_EXTENSIONS
    ])

    if not image_files:
        print(f"No images found in {input_dir}")
        return

    print(f"Found {len(image_files)} image(s)")

    device = "cuda" if torch.cuda.is_available() else "cpu"
    print(f"Using device: {device}")

    processor = Owlv2Processor.from_pretrained(MODEL_ID)
    model = Owlv2ForObjectDetection.from_pretrained(MODEL_ID).to(device)
    model.eval()

    texts = [CLASSES]

    coco_path = output_path / "_annotations.coco.json"
    coco, image_id, annotation_id, existing_filenames = load_or_create_coco(coco_path)

    for img_path in image_files:
        if img_path.name in existing_filenames:
            print(f"  Skipping already-annotated image: {img_path.name}")
            continue

        print(f"\n[{image_id + 1}] {img_path.name}")

        image = Image.open(img_path).convert("RGB")
        image = image.rotate(-90, expand=True)
        w, h = image.size

        image.save(images_clean / img_path.name)

        inputs = processor(
            text=texts,
            images=image,
            return_tensors="pt",
        ).to(device)

        with torch.no_grad():
            outputs = model(**inputs)

        target_sizes = torch.Tensor([[h, w]]).to(device)
        results = processor.post_process_grounded_object_detection(
            outputs=outputs,
            target_sizes=target_sizes,
            threshold=CONFIDENCE_THRESHOLD,
        )[0]

        coco["images"].append({
            "id": image_id,
            "file_name": img_path.name,
            "width": w,
            "height": h,
        })

        n_detections = len(results["scores"])
        print(f"  Detections above threshold: {n_detections}")

        debug_image = image.copy()
        draw = ImageDraw.Draw(debug_image)

        try:
            font = ImageFont.truetype(
                "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 14
            )
        except Exception:
            font = ImageFont.load_default()

        if n_detections == 0:
            print("  No detections, skipping annotation.")
        else:
            best_idx    = results["scores"].argmax().item()
            score_val   = results["scores"][best_idx].item()
            label_name  = CLASSES[results["labels"][best_idx].item()]
            category_id = get_or_create_category(coco, label_name)
            xmin, ymin, xmax, ymax = results["boxes"][best_idx].tolist()

            print(f"  [TOP-1] {label_name}: {score_val:.3f}  [{xmin:.1f}, {ymin:.1f}, {xmax:.1f}, {ymax:.1f}]")

            bbox_coco = xywh_from_xyxy(xmin, ymin, xmax, ymax)
            area = bbox_coco[2] * bbox_coco[3]

            coco["annotations"].append({
                "id": annotation_id,
                "image_id": image_id,
                "category_id": category_id,
                "bbox": [round(v, 2) for v in bbox_coco],
                "area": round(area, 2),
                "score": round(score_val, 4),
                "iscrowd": 0,
            })
            annotation_id += 1

            color = CLASS_COLORS.get(label_name, "#FFFFFF")
            draw.rectangle([(xmin, ymin), (xmax, ymax)], outline=color, width=3)
            label_text = f"{label_name} {score_val:.2f}"
            bbox_text = draw.textbbox((xmin, ymin - 16), label_text, font=font)
            draw.rectangle(bbox_text, fill=color)
            draw.text((xmin, ymin - 16), label_text, fill="black", font=font)

        debug_image.save(images_debug / img_path.name)
        image_id += 1

        with open(coco_path, "w") as f:
            json.dump(coco, f, indent=2)

    print(f"\nDone.")
    print(f"  Clean images (Edge Impulse) → {images_clean}")
    print(f"  Debug images (verification) → {images_debug}")
    print(f"  COCO JSON                   → {coco_path}")
    print(f"  Total annotations: {annotation_id}")


# ==========================================
# ENTRYPOINT
# ==========================================

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="OWLv2 batch auto-annotator → COCO JSON")
    parser.add_argument("input_dir",  type=str, help="Carpeta con imágenes de entrada")
    parser.add_argument("output_dir", type=str, help="Carpeta de salida")
    args = parser.parse_args()

    main(args.input_dir, args.output_dir)