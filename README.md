# Flow Pro Passive Income Studio

Hệ thống tự động hóa 100% khâu hậu kỳ & **tự động đẩy sản phẩm lên các kênh chấp nhận video AI (YouTube Data API v3, Vecteezy SFTP, MotionElements FTPS, Adobe Stock SFTP)** tối ưu riêng cho tài khoản **Google AI Pro**. *(Đã loại bỏ hoàn toàn Pond5 do chính sách 2026 cấm nội dung AI.)*

## Cơ chế tự động hoàn toàn (GitHub Actions)

Workflow [.github/workflows/daily_pipeline.yml](.github/workflows/daily_pipeline.yml) tự chạy trong **2 trường hợp**:
- **Ngay lập tức** khi bạn kéo thả clip 1080p mới vào thư mục `inbox/` trên GitHub.
- **Định kỳ mỗi ngày lúc 00:15 giờ Việt Nam (`15 17 * * *` UTC)**.

Mỗi lần chạy, hệ thống tự động:
1. Kiểm định 1080p, tự sửa lỗi tên file `.mp4.mp4`, xuất CSV chuẩn **Adobe Stock**, **Vecteezy** (tên gạch ngang `-` không đuôi file) và **MotionElements** (file `.zip` đóng gói riêng từng clip), cùng bộ sản phẩm **Gumroad/Payhip** (`.zip` + ảnh preview + `SALES_COPY.md`).
2. **Tự dựng Video YouTube Pomodoro 1 giờ** (nhạc nền hòa âm không bản quyền + âm thanh mưa / lò sưởi / sóng biển / cosmic + chuông 25/5 + Thumbnail 1280×720) và **tự đăng thẳng lên YouTube** kèm cờ `containsSyntheticMedia: true`.
3. **Tự động đẩy MP4 mới sang Vecteezy** qua SFTP chính thức (kèm `vecteezy_batch.csv`).
4. **Tự động đẩy ZIP mới sang MotionElements** qua Explicit FTPS (`ftp.motionelements.com:21`).
5. **Tự động đẩy MP4 mới sang Adobe Stock** qua SFTP chính thức (`sftp.contributor.adobestock.com:22`) — bỏ qua file đã đẩy nhờ `state/published_manifest.json`.

## Bảng Secret cần gắn 1 lần duy nhất

Vào **Settings → Secrets and variables → Actions → New repository secret**:

| Secret | Sàn tự động đẩy lên | Cách lấy (1 lần duy nhất) |
| :--- | :--- | :--- |
| `YOUTUBE_TOKEN_JSON` | **YouTube Data API v3** *(Ưu tiên #1)* | Chạy 1 lần trên máy: `python3 youtube_upload.py auth --secrets client_secrets.json --token youtube_token.json` rồi dán toàn bộ nội dung file `youtube_token.json` |
| `VECTEEZY_SFTP_HOST`, `VECTEEZY_SFTP_USER`, `VECTEEZY_SFTP_PASS` | **Vecteezy SFTP** *(Thay Pond5 #1)* | Vào [Vecteezy Contributors](https://www.vecteezy.com/contributors) → bật **Upload Settings** (`AI-Generated = true`, `Auto Submit`, `License = free`) → lấy thông tin SFTP |
| `MOTIONELEMENTS_FTP_USER` & `MOTIONELEMENTS_FTP_PASS` | **MotionElements FTPS** *(Thay Pond5 #2)* | Đăng ký **AI-Generated Content Account** tại [MotionElements Artists](https://www.motionelements.com/artists) → lấy thông tin FTPS (`ftp.motionelements.com:21`) |
| `ADOBE_SFTP_USER` & `ADOBE_SFTP_PASS` | **Adobe Stock SFTP** *(Kênh phụ)* | Hoàn tất W-8BEN trên [Adobe Stock Contributor](https://contributor.stock.adobe.com) → **Upload** → **Learn more** cạnh dòng SFTP → **Generate password** |
| `GEMINI_API_KEY` | **Tự tạo clip qua Google GenAI API** | Nhận credit Pro tại [aistudio.google.com](https://aistudio.google.com/apikey) *(video API tránh watermark giao diện web VN)* |
| `GDRIVE_TOKEN_JSON` *(tùy chọn)* | **Google Drive Sync** | OAuth2 token JSON có quyền Drive API v3 |
