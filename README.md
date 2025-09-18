# 🎬 Upload Video to Cloudflare R2 with FastAPI

This repository contains 2 implementation approaches for uploading videos to **Cloudflare R2** using **FastAPI**:

1. **`main.py`** → Direct upload (suitable for small files, backend processes ffmpeg before pushing to R2).  
2. **`main_1.py`** → Multipart upload (suitable for large files, frontend uploads chunks directly to R2, backend optimizes with background task after completion).  

---

## ⚙️ Environment Setup

### Requirements
- Python 3.9+  
- Cloudflare R2 bucket  
- ffmpeg (for faststart optimization)  

### Install Dependencies
```bash
pip install fastapi uvicorn boto3 python-multipart
sudo apt install ffmpeg
```

### R2 Configuration
Export environment variables (or modify directly in code):

```bash
export R2_ACCOUNT_ID=<your_account_id>
export R2_ACCESS_KEY=<your_access_key>
export R2_SECRET_KEY=<your_secret_key>
export R2_BUCKET_NAME=<your_bucket>
```

---

## 🚀 1. Direct Upload (main.py)
Suitable for small files (<50MB) or when backend can handle the bandwidth.

### Flow Step by Step
1. **FE → BE**: Frontend calls `POST /upload_video/` to send file.

2. **Backend**:
   - Save temporary file.
   - Run `ffmpeg -movflags faststart` to move metadata (moov atom) to the beginning of file.
   - Upload optimized file to R2 using `s3.upload_fileobj`.

3. **FE → BE**: When playback is needed, call `GET /get-video/{filename}`.

4. **BE → FE**: Backend returns presigned URL (5 minutes).

5. **FE → R2**: Browser loads video directly from R2 (plays immediately due to optimization).

### Main APIs
- `POST /upload/` → Upload regular file.
- `POST /upload_video/` → Upload video + optimize faststart.
- `GET /signed-url/{filename}` → Get presigned URL (expires in 5 seconds).
- `GET /get/{filename}` → Stream file through backend.
- `GET /get-video/{filename}` → Get presigned URL (expires in 5 minutes).

---

## 🚀 2. Multipart Upload (main_1.py)
Suitable for large files (100MB → GB).  
Backend only provides URLs and optimizes in background → no bandwidth bottleneck.

### Flow Step by Step
1. **FE → BE**: `POST /init-upload?filename=main.mp4`
   - Backend calls `create_multipart_upload` → returns `upload_id`.

2. **FE → BE**: Request presigned URL for each chunk
   - `GET /sign-part?filename=main.mp4&upload_id=xxx&part_number=1`
   - Backend returns presigned URL.

3. **FE → R2**: Upload chunk directly via presigned URL
   - Send `PUT url` with body = chunk (>= 5MB, except last part).
   - R2 returns ETag.
   - Frontend stores `{ETag, PartNumber}`.

4. **FE → BE**: Call `POST /complete-upload` with parts list
   - Backend calls `complete_multipart_upload`.
   - R2 assembles into original file.

5. **Backend runs Background Task**:
   - Download file from R2.
   - Optimize faststart (ffmpeg).
   - Re-upload file to R2.

6. **FE → BE**: When playing, call `GET /get-video/{filename}`.
   - **BE → FE**: Backend returns presigned URL (5 minutes).
   - **FE → R2**: Browser plays video from R2. If not optimized initially → slightly slow, but after a few seconds file gets optimized → smooth playback.

### Main APIs
- `POST /init-upload/` → Initialize multipart upload.
- `GET /sign-part/` → Get presigned URL for 1 chunk.
- `POST /complete-upload/` → Complete upload + backend optimize in background.
- `GET /get-video/{filename}` → Get presigned URL to play video.

---

## 📊 Comparison of 2 Approaches

| Criteria | main.py (direct upload) | main_1.py (multipart) |
|----------|-------------------------|------------------------|
| Suitable file size | < 50MB | > 50MB, up to GB |
| Backend bandwidth | High (file goes through BE) | Low (FE → R2 directly) |
| Faststart optimization | BE does immediately on upload | BE does background task |
| Video ready time | Immediately after upload | May delay a few seconds |
| Frontend experience | Simple | More complex (chunking) |

---

## 📝 Conclusion

- **Small files** → use `main.py`: Backend processes video then uploads to R2.
- **Large files** → use `main_1.py`: Frontend uploads multipart directly to R2, backend optimizes later.

In the future, background tasks can be separated into workers (Celery, Kafka, Cloudflare Worker) for better scaling.

---

## ▶️ Running the Application

Start FastAPI:

```bash
uvicorn main:app --reload --port 8000
# or
uvicorn main_1:app --reload --port 8000
```