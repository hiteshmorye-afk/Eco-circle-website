from flask import Flask, request, jsonify
from flask_cors import CORS
from werkzeug.utils import secure_filename
import os
from datetime import datetime
from transformers import AutoImageProcessor, SiglipForImageClassification
from PIL import Image
import torch
import io
import logging

# Configure logging
logging.basicConfig(level=logging.INFO, 
                   format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

app = Flask(__name__)
CORS(app, resources={r"/api/*": {"origins": "*"}})

# Paths and limits
UPLOAD_DIR = "uploads"
ALLOWED_EXT = {"png", "jpg", "jpeg"}
MAX_FILE_SIZE_MB = 16

os.makedirs(UPLOAD_DIR, exist_ok=True)
app.config["UPLOAD_FOLDER"] = UPLOAD_DIR
app.config["MAX_CONTENT_LENGTH"] = MAX_FILE_SIZE_MB * 1024 * 1024

# Load model
logger.info("🔄 Loading SIGLIP model, please wait...")
try:
    model_name = "prithivMLmods/Augmented-Waste-Classifier-SigLIP2"
    model = SiglipForImageClassification.from_pretrained(model_name)
    processor = AutoImageProcessor.from_pretrained(model_name)
    
    # Log model configuration
    logger.info(f"Model config: {model.config}")
    
    # Fine-grained class labels
    labels = {
        "0": "Battery", "1": "Biological", "2": "Cardboard", "3": "Clothes", 
        "4": "Glass", "5": "Metal", "6": "Paper", "7": "Plastic", 
        "8": "Shoes", "9": "Trash"
    }

    # Map fine-grained labels to Wet/Dry Waste
    wet_dry_map = {
        "Battery": "Dry Waste",
        "Biological": "Wet Waste",
        "Cardboard": "Dry Waste",
        "Clothes": "Dry Waste",
        "Glass": "Dry Waste",
        "Metal": "Dry Waste",
        "Paper": "Dry Waste",
        "Plastic": "Dry Waste",
        "Shoes": "Dry Waste",
        "Trash": "Wet Waste"
    }
    
    model_loaded = True
    logger.info("✅ SIGLIP model loaded successfully!")
    logger.info(f"Available labels: {labels}")
except Exception as e:
    logger.error(f"✗ Failed to load model: {e}", exc_info=True)
    model_loaded = False

def allowed_file(filename: str) -> bool:
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXT

@app.route("/api/health", methods=["GET"])
def health():
    return jsonify({
        "status": "online",
        "model_loaded": model_loaded,
        "timestamp": datetime.now().isoformat()
    })

@app.route("/api/classify", methods=["POST"])
def classify():
    if not model_loaded:
        return jsonify({"success": False, "error": "Model not loaded"}), 500

    if "image" not in request.files:
        return jsonify({"success": False, "error": "No image field in form-data"}), 400

    file = request.files["image"]
    if file.filename == "":
        return jsonify({"success": False, "error": "No file selected"}), 400
    if not allowed_file(file.filename):
        return jsonify({"success": False, "error": f"Invalid file type. Allowed: {', '.join(ALLOWED_EXT)}"}), 400

    try:
        # Read and log image details
        img = Image.open(io.BytesIO(file.read())).convert("RGB")
        logger.info(f"📸 Input image size: {img.size}, mode: {img.mode}")

        # Preprocess and log tensor shapes
        inputs = processor(images=img, return_tensors="pt")
        input_shape = inputs['pixel_values'].shape
        logger.info(f"🔄 Preprocessed input tensor shape: {input_shape}")

        # Run inference with debug logging
        with torch.no_grad():
            outputs = model(**inputs)
            logits = outputs.logits
            logger.info(f"🧮 Logits shape: {logits.shape}")
            logger.info(f"🔢 Logits min/max: {logits.min().item():.3f}/{logits.max().item():.3f}")

            # Get prediction details
            probs = torch.nn.functional.softmax(logits, dim=-1)
            predicted_class_idx = logits.argmax(-1).item()
            confidence = float(probs.max().item())
            
            # Log all probabilities for debugging
            class_probs = {labels[str(i)]: float(probs[0][i]) for i in range(len(labels))}
            logger.info(f"📊 Class probabilities:\n" + "\n".join(
                f"{cls}: {prob:.3f}" for cls, prob in sorted(
                    class_probs.items(), key=lambda x: x[1], reverse=True
                )[:3]  # Show top 3
            ))

        predicted_class = labels[str(predicted_class_idx)]
        waste_type = wet_dry_map[predicted_class]
        category = "wet" if waste_type == "Wet Waste" else "dry"

        logger.info(f"🏷️ Predicted class: {predicted_class} (idx: {predicted_class_idx})")
        logger.info(f"♻️ Waste type: {waste_type}, Category: {category}")
        logger.info(f"📈 Confidence: {confidence:.3f}")

        result = {
            "predicted_class": predicted_class,
            "waste_type": waste_type,
            "category": category,
            "confidence": round(confidence * 100, 2)
        }
        
        return jsonify({"success": True, "result": result}), 200
    except Exception as e:
        logger.error("❌ Classification failed", exc_info=True)
        return jsonify({"success": False, "error": str(e)}), 500

@app.errorhandler(413)
def too_large(e):
    return jsonify({"success": False, "error": f"File too large. Max {MAX_FILE_SIZE_MB}MB"}), 413

if __name__ == "__main__":
    logger.info(f"🚀 API running on http://localhost:5000")
    app.run(debug=True, port=5000)