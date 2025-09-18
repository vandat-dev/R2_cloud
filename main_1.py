from fastapi import FastAPI, BackgroundTasks, HTTPException, Query
from pydantic import BaseModel
from typing import List
import boto3
from botocore.client import Config
import subprocess, os, tempfile

from starlette.middleware.cors import CORSMiddleware

app = FastAPI()

# Config R2 (thay bằng giá trị thật của bạn)
R2_ACCOUNT_ID = os.getenv("R2_ACCOUNT_ID", "")
R2_ACCESS_KEY = os.getenv("R2_ACCESS_KEY", "")
R2_SECRET_KEY = os.getenv("R2_SECRET_KEY", "")
R2_BUCKET_NAME = os.getenv("R2_BUCKET_NAME", "")

R2_ENDPOINT = f"https://20d4da4bcaa9......42aabc9e552b.r2.cloudflarestorage.com"

s3 = boto3.client(
    "s3",
    endpoint_url=R2_ENDPOINT,
    aws_access_key_id=R2_ACCESS_KEY,
    aws_secret_access_key=R2_SECRET_KEY,
    config=Config(signature_version="s3v4"),
    region_name="auto",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# Init multipart upload
@app.post("/init-upload/")
def init_upload(filename: str = Query(...)):
    try:
        res = s3.create_multipart_upload(Bucket=R2_BUCKET_NAME, Key=filename)
        return {"upload_id": res["UploadId"], "filename": filename}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# Get presigned URL cho từng chunk
@app.get("/sign-part/")
def sign_part(filename: str, upload_id: str, part_number: int):
    try:
        url = s3.generate_presigned_url(
            "upload_part",
            Params={
                "Bucket": R2_BUCKET_NAME,
                "Key": filename,
                "UploadId": upload_id,
                "PartNumber": part_number,
            },
            ExpiresIn=3600,
        )
        return {"url": url}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# Model cho complete-upload
class Part(BaseModel):
    ETag: str
    PartNumber: int


@app.post("/complete-upload/")
def complete_upload(filename: str, upload_id: str, parts: List[Part], background_tasks: BackgroundTasks = None):
    try:
        # Hoàn tất upload gốc
        res = s3.complete_multipart_upload(
            Bucket=R2_BUCKET_NAME,
            Key=filename,
            UploadId=upload_id,
            MultipartUpload={"Parts": [p.model_dump() for p in parts]},
        )

        # Sau khi complete → chạy background task optimize
        if background_tasks:
            background_tasks.add_task(optimize_and_reupload, filename)

        return {"message": "Upload complete, optimize task started", "location": res["Location"]}

    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


def optimize_and_reupload(filename: str):
    """Background task: download file từ R2 → optimize → upload lại R2"""
    try:
        # Tạo file tạm
        tmp_in = tempfile.NamedTemporaryFile(delete=False, suffix=".mp4")
        tmp_out_path = tmp_in.name.replace(".mp4", "_faststart.mp4")
        tmp_in.close()

        # Download từ R2
        s3.download_file(R2_BUCKET_NAME, filename, tmp_in.name)

        # Optimize faststart
        subprocess.run(
            ["ffmpeg", "-i", tmp_in.name, "-movflags", "faststart", "-c", "copy", tmp_out_path],
            check=True
        )

        # Upload lại vào R2 (trong thư mục optimized/)
        with open(tmp_out_path, "rb") as f:
            s3.upload_fileobj(f, R2_BUCKET_NAME, f"{filename}", ExtraArgs={"ContentType": "video/mp4"})

        print(f"[OK] Optimized and reuploaded: {filename}")

    except Exception as e:
        print(f"[ERROR] optimize task failed: {e}")
    finally:
        # Cleanup
        if os.path.exists(tmp_in.name):
            os.remove(tmp_in.name)
        if os.path.exists(tmp_out_path):
            os.remove(tmp_out_path)


# Lấy presigned URL để play video
@app.get("/get-video/{filename}")
def get_video(filename: str):
    try:
        url = s3.generate_presigned_url(
            "get_object",
            Params={"Bucket": R2_BUCKET_NAME, "Key": filename},
            ExpiresIn=300,  # 5 phút
        )
        return {"url": url}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
