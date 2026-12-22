from io import BytesIO
from hashlib import sha256
from pathlib import Path
import base64

from PIL import UnidentifiedImageError
from PIL import Image
from PIL.BmpImagePlugin import BmpImageFile
from PIL.JpegImagePlugin import JpegImageFile
from PIL.PngImagePlugin import PngImageFile
from PIL.WebPImagePlugin import WebPImageFile
import numpy as np


IMAGE_EXTENSIONS = {"JPEG": ".jpg", "PNG": ".png", "WEBP": ".webp", "BMP": ".bmp"}
MAX_IMAGE_BYTES = 12 * 1024 * 1024
MAX_IMAGE_PIXELS = 16_000_000


class ImageValidationError(ValueError):
    pass


def decode_upload(payload):
    payload = payload.split(",", 1)[-1]
    if len(payload) > ((MAX_IMAGE_BYTES + 2) // 3) * 4:
        raise ImageValidationError("图片不能超过 12 MiB")
    try:
        data = base64.b64decode(payload, validate=True)
    except (ValueError, TypeError) as exc:
        raise ImageValidationError("图片编码无效") from exc
    if not data or len(data) > MAX_IMAGE_BYTES:
        raise ImageValidationError("图片为空或超过 12 MiB")
    return data


def validate_dimensions(width, height):
    if min(width, height) < 128 or width * height > MAX_IMAGE_PIXELS:
        raise ImageValidationError("图片宽高须至少为 128 像素，且不超过 1600 万像素")


def read_dicom(data):
    """Support single-frame uncompressed CR/DX; do not expose patient tags."""
    import pydicom
    from pydicom.errors import InvalidDicomError
    from pydicom.pixels import apply_modality_lut, apply_voi_lut

    try:
        ds = pydicom.dcmread(BytesIO(data))
        if ds.get("Modality") not in ("CR", "DX"):
            raise ImageValidationError("仅支持 CR/DX X 射线 DICOM 图像")
        body_part = str(ds.get("BodyPartExamined", "")).strip().upper()
        if body_part and body_part not in ("CHEST", "THORAX", "LUNG"):
            raise ImageValidationError("DICOM 检查部位不是胸部")
        if int(ds.get("NumberOfFrames", 1)) != 1 or int(ds.get("SamplesPerPixel", 1)) != 1:
            raise ImageValidationError("当前仅支持单帧灰度 DICOM")
        if ds.file_meta.TransferSyntaxUID.is_compressed:
            raise ImageValidationError("暂不支持压缩 DICOM，请使用未压缩胸片")
        if ds.get("PhotometricInterpretation") not in ("MONOCHROME1", "MONOCHROME2"):
            raise ImageValidationError("不支持该 DICOM 灰度编码")
        validate_dimensions(int(ds.Columns), int(ds.Rows))
        pixels = apply_voi_lut(apply_modality_lut(ds.pixel_array, ds), ds).astype(np.float32)
        low, high = float(pixels.min()), float(pixels.max())
        if high <= low:
            raise ImageValidationError("DICOM 图像没有有效灰度变化")
        raster = np.clip((pixels - low) * 255 / (high - low), 0, 255).astype(np.uint8)
        if ds.PhotometricInterpretation == "MONOCHROME1":
            raster = 255 - raster
        return Image.fromarray(raster).convert("RGB"), {"modality": str(ds.Modality), "body_part": body_part}
    except ImageValidationError:
        raise
    except (InvalidDicomError, AttributeError, ValueError, TypeError, RuntimeError, NotImplementedError) as exc:
        raise ImageValidationError("无法解码该 DICOM 图像") from exc


def assess_quality(image):
    sample = image.convert("L")
    sample.thumbnail((512, 512))
    gray = np.asarray(sample, dtype=np.float32)
    contrast = float(np.percentile(gray, 95) - np.percentile(gray, 5))
    # Discrete Laplacian is a technical sharpness proxy, not a clinical quality score.
    lap = gray[1:-1, :-2] + gray[1:-1, 2:] + gray[:-2, 1:-1] + gray[2:, 1:-1] - 4 * gray[1:-1, 1:-1]
    sharpness = float(lap.var())
    clipping = float(np.mean((gray <= 3) | (gray >= 252)))
    warnings = []
    if contrast < 20:
        warnings.append("灰度对比度偏低")
    if sharpness < 12:
        warnings.append("图像可能模糊")
    if clipping > 0.35:
        warnings.append("存在大面积极亮或极暗像素")
    if contrast < 4:
        raise ImageValidationError("图像近乎空白或没有有效对比度，请重新上传")
    return {
        "contrast": round(contrast, 2),
        "sharpness": round(sharpness, 2),
        "clipping_fraction": round(clipping, 4),
        "warnings": warnings,
        "method": "technical_heuristics_v1",
    }


def inspect_upload(data):
    """Decode input and return a normalized RGB image plus safe technical metadata."""
    extra = {}
    try:
        if data[128:132] == b"DICM":
            image, extra = read_dicom(data)
            image_format = "DICOM"
        else:
            with open_supported_image(data) as original:
                validate_dimensions(*original.size)
                image_format = original.format
                original.load()
                image = original.convert("RGB")
        validate_dimensions(*image.size)
        quality = assess_quality(image)
    except ImageValidationError:
        raise
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError, SyntaxError, ValueError) as exc:
        raise ImageValidationError("无法读取图片，请上传有效胸片或受支持的 DICOM") from exc
    info = {
        "sha256": sha256(data).hexdigest(),
        "width": image.width,
        "height": image.height,
        "format": image_format,
        "quality": quality,
        **extra,
    }
    return image, info


def make_preview(image):
    preview = image.copy()
    preview.thumbnail((1024, 1024))
    output = BytesIO()
    preview.save(output, format="JPEG", quality=88)
    return "data:image/jpeg;base64," + base64.b64encode(output.getvalue()).decode("ascii")


def prepare_screening_image(payload, directory, confirmed):
    data = decode_upload(payload)
    image, info = inspect_upload(data)
    if not confirmed:
        raise ImageValidationError("请先由医师核对影像属于胸片、完整清晰且对应当前患者")
    info["clinician_confirmed"] = True
    # Use lossless PNG for decoded DICOM, and keep original raster bytes for other formats.
    path = Path(directory) / ("upload.png" if info["format"] == "DICOM" else "upload" + IMAGE_EXTENSIONS[info["format"]])
    if info["format"] == "DICOM":
        image.save(path, format="PNG")
    else:
        path.write_bytes(data)
    return str(path), info, make_preview(image)


def open_supported_image(data):
    """Use Pillow's built-in decoders for the upload formats."""
    source = BytesIO(data)
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return PngImageFile(source)
    if data.startswith(b"\xff\xd8\xff"):
        return JpegImageFile(source)
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return WebPImageFile(source)
    if data.startswith(b"BM"):
        return BmpImageFile(source)
    raise UnidentifiedImageError("Unsupported image format")


def describe_uploaded_image(path):
    data = Path(path).read_bytes()
    with open_supported_image(data) as image:
        info = {
            "sha256": sha256(data).hexdigest(),
            "width": image.width,
            "height": image.height,
            "format": image.format,
        }
        preview = image.convert("RGB")
    return info, make_preview(preview)
