# Flow Pro Passive Income Studio

Hệ thống tự động hóa 100% khâu hậu kỳ & **tự động đẩy sản phẩm lên sàn (Adobe Stock SFTP, Pond5 FTP, YouTube Data API v3)** tối ưu riêng cho tài khoản **Google AI Pro**.

## Cơ chế tự động hoàn toàn (GitHub Actions)

Workflow [.github/workflows/daily_pipeline.yml](.github/workflows/daily_pipeline.yml) tự chạy trong **2 trường hợp**:
- **Ngay lập tức** khi bạn kéo thả clip 1080p mới vào thư mục `inbox/` trên GitHub.
- **Định kỳ mỗi ngày lúc 00:15 giờ Việt Nam (`15 17 * * *` UTC)**.

Mỗi lần chạy, hệ thống tự động:
1. Kiểm định 1080p, tự sửa lỗi tên file `.mp4.mp4`, xuất CSV chuẩn Adobe Stock & Pond5, đóng gói bộ sản phẩm Gumroad/Etsy (`.zip` + ảnh preview + `SALES_COPY.md`).
2. **Tự động đẩy MP4 mới sang Adobe Stock** qua SFTP chính thức (`sftp.contributor.adobestock.com:22`) — bỏ qua file đã đẩy nhờ `state/published_manifest.json`.
3. **Tự động đẩy MP4 mới sang Pond5** qua FTP/FTPS chính thức (`ftp.pond5.com:21`).
4. **Tự dựng Video YouTube Pomodoro 1 giờ** (âm thanh mưa / lò sưởi / sóng biển / focus 100% không bản quyền + chuông 25/5 + Thumbnail 1280×720) và **tự đăng thẳng lên YouTube** kèm cờ `containsSyntheticMedia: true`.

## Bảng Secret cần gắn 1 lần duy nhất

Vào **Settings → Secrets and variables → Actions → New repository secret**:

| Secret | Sàn tự động đẩy lên | Cách lấy (1 lần duy nhất) |
| :--- | :--- | :--- |
| `ADOBE_SFTP_USER` & `ADOBE_SFTP_PASS` | **Adobe Stock SFTP** | Vào [Adobe Stock Contributor](https://contributor.stock.adobe.com) → **Upload** → bấm **Learn more** cạnh dòng SFTP → bấm **Generate password** (User là mã số Contributor ID, Pass là mật khẩu vừa tạo) |
| `POND5_FTP_USER` & `POND5_FTP_PASS` | **Pond5 FTP/FTPS** | Vào [Pond5](https://www.pond5.com) → **Account → FTP** → lấy Username & đặt mật khẩu FTP |
| `YOUTUBE_TOKEN_JSON` | **YouTube Data API v3** | Chạy 1 lần trên máy: `python3 youtube_upload.py auth --secrets client_secrets.json --token youtube_token.json` rồi dán toàn bộ nội dung file `youtube_token.json` |
| `GEMINI_API_KEY` | **Tự tạo clip qua Google GenAI API** | Nhận credit Pro tại [aistudio.google.com](https://aistudio.google.com/apikey) |
| `GDRIVE_TOKEN_JSON` *(tùy chọn)* | **Google Drive Sync** | OAuth2 token JSON có quyền Drive API v3 |
