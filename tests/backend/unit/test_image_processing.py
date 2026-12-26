from io import BytesIO

from PIL import Image, PngImagePlugin
import pytest

from backend.infra.media.images import (
    ImageDimensionsError,
    ImageTooLargeError,
    ImageValidationError,
    process_image,
    process_image_as,
)


def encoded_image(image_format, *, size=(16, 12)):
    mode = "RGBA" if image_format in {"PNG", "WEBP"} else "RGB"
    image = Image.new(
        mode, size, (20, 80, 140, 180) if mode == "RGBA" else (20, 80, 140)
    )
    output = BytesIO()
    options = {}
    if image_format == "JPEG":
        exif = Image.Exif()
        exif[0x010E] = "private metadata"
        options["exif"] = exif
    elif image_format == "PNG":
        metadata = PngImagePlugin.PngInfo()
        metadata.add_text("Comment", "private metadata")
        options["pnginfo"] = metadata
    elif image_format == "WEBP":
        exif = Image.Exif()
        exif[0x010E] = "private metadata"
        options["exif"] = exif
    image.save(output, format=image_format, **options)
    return output.getvalue()


@pytest.mark.parametrize(
    ("image_format", "mime_type"),
    [
        ("JPEG", "image/jpeg"),
        ("PNG", "image/png"),
        ("WEBP", "image/webp"),
    ],
)
def test_processing_decodes_reencodes_and_strips_metadata(image_format, mime_type):
    result = process_image(encoded_image(image_format))

    assert result.mime_type == mime_type
    assert (result.width, result.height) == (16, 12)
    assert result.size_bytes == len(result.content)
    with Image.open(BytesIO(result.content)) as decoded:
        decoded.load()
        assert decoded.format == image_format
        assert not decoded.getexif()
        assert "Comment" not in decoded.info
        assert "xmp" not in decoded.info
        assert "icc_profile" not in decoded.info


def test_processing_preserves_png_transparency():
    result = process_image(encoded_image("PNG"))

    with Image.open(BytesIO(result.content)) as decoded:
        assert decoded.mode == "RGBA"
        assert decoded.getpixel((0, 0))[3] == 180


def test_processing_can_construct_the_profile_image_dto_expected_by_auth():
    result = process_image_as(
        encoded_image("PNG"),
        lambda content, mime_type, width, height: (
            content,
            mime_type,
            width,
            height,
        ),
    )

    assert result[1:] == ("image/png", 16, 12)
    with Image.open(BytesIO(result[0])) as decoded:
        assert decoded.format == "PNG"


@pytest.mark.parametrize("content", [b"", b"not an image"])
def test_processing_rejects_empty_or_undecodable_content(content):
    with pytest.raises(ImageValidationError):
        process_image(content)


def test_processing_rejects_oversized_input_and_output_dimensions():
    with pytest.raises(ImageTooLargeError):
        process_image(b"x" * (5 * 1024 * 1024 + 1))

    oversized_dimensions = encoded_image("PNG", size=(4097, 1))
    with pytest.raises(ImageDimensionsError):
        process_image(oversized_dimensions)


def test_processing_rejects_animated_webp():
    first = Image.new("RGB", (4, 4), "red")
    second = Image.new("RGB", (4, 4), "blue")
    output = BytesIO()
    first.save(
        output,
        format="WEBP",
        save_all=True,
        append_images=[second],
        duration=100,
        loop=0,
    )

    with pytest.raises(ImageValidationError):
        process_image(output.getvalue())
