from fastapi import FastAPI, File, UploadFile, HTTPException
from fastapi.responses import StreamingResponse
import boto3
from botocore.client import Config
import os
import subprocess
import tempfile
import mimetypes
app = FastAPI()

# Thông tin R2 (set qua env hoặc điền trực tiếp)
R2_ACCOUNT_ID = os.getenv("R2_ACCOUNT_ID", "")
R2_ACCESS_KEY = os.getenv("R2_ACCESS_KEY", "")
R2_SECRET_KEY = os.getenv("R2_SECRET_KEY", "")
R2_BUCKET_NAME = os.getenv("R2_BUCKET_NAME", "")

R2_ENDPOINT = f"https://20d4da4bca......aabc9e552b.r2.cloudflarestorage.com"

# Tạo client S3 (R2)
s3 = boto3.client(
    "s3",
    endpoint_url=R2_ENDPOINT,
    aws_access_key_id=R2_ACCESS_KEY,
    aws_secret_access_key=R2_SECRET_KEY,
    config=Config(signature_version="s3v4"),
    region_name="auto",
)

# API Upload
@app.post("/upload/")
async def upload_file(file: UploadFile = File(...)):
    s3.upload_fileobj(file.file, R2_BUCKET_NAME, file.filename)
    return {"message": "Upload thành công", "file": file.filename}

@app.post("/upload_video/")
async def upload_file(file: UploadFile = File(...)):
    try:
        # Tạo file tạm cho input
        with tempfile.NamedTemporaryFile(delete=False, suffix=".mp4") as tmp_in:
            tmp_in.write(await file.read())
            tmp_in_path = tmp_in.name

        tmp_out_path = tmp_in_path.replace(".mp4", "_faststart.mp4")

        # Chạy ffmpeg optimize faststart
        subprocess.run(
            ["ffmpeg", "-i", tmp_in_path, "-movflags", "faststart", "-c", "copy", tmp_out_path],
            check=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )

        # Xác định Content-Type
        mime_type, _ = mimetypes.guess_type(file.filename)
        if mime_type is None:
            mime_type = "application/octet-stream"

        # Upload file đã tối ưu lên R2
        with open(tmp_out_path, "rb") as f:
            s3.upload_fileobj(
                f,
                R2_BUCKET_NAME,
                file.filename,
                ExtraArgs={"ContentType": mime_type}
            )

        # Dọn file tạm
        os.remove(tmp_in_path)
        os.remove(tmp_out_path)

        return {"message": "Upload thành công (đã optimize faststart)", "file": file.filename, "content_type": mime_type}

    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

# API tạo presigned URL chỉ sống 5 giây
@app.get("/signed-url/{filename}")
def get_signed_url(filename: str):
    try:
        url = s3.generate_presigned_url(
            "get_object",
            Params={"Bucket": R2_BUCKET_NAME, "Key": filename},
            ExpiresIn=10  # Hết hạn sau 5 giây
        )
        return {"url": url}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

# API Get file
@app.get("/get/{filename}")
def get_file(filename: str):
    try:
        obj = s3.get_object(Bucket=R2_BUCKET_NAME, Key=filename)
        return StreamingResponse(
            obj["Body"],
            media_type=obj["ContentType"],
            headers={"Content-Disposition": f"inline; filename={filename}"}
        )
    except Exception as e:
        raise HTTPException(status_code=404, detail=str(e))


@app.get("/get-video/{filename}")
def get_video(filename: str):
    try:
        url = s3.generate_presigned_url(
            "get_object",
            Params={"Bucket": R2_BUCKET_NAME, "Key": filename},
            ExpiresIn=300  # URL sống 5 phút
        )
        return {"url": url}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))