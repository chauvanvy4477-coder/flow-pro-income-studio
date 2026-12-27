# Flow Pro Passive Income Studio

Hệ thống tự động hóa quy trình sản xuất & phân phối **thu nhập thụ động đa kênh (1 clip → 3 nguồn tiền)** tối ưu riêng cho tài khoản **Google AI Pro** (~2.500 credit/tháng = 50 credit/ngày + 1.000 credit/tháng + đặc quyền **Upscale 1080p miễn phí**).

## Lịch chạy tự động hàng ngày (GitHub Actions)

Workflow [.github/workflows/daily_pipeline.yml](.github/workflows/daily_pipeline.yml) được lập lịch chạy tự động mỗi ngày lúc **00:15 giờ Việt Nam (`15 17 * * *` UTC)** và có thể bấm chạy thủ công bất kỳ lúc nào trong tab **Actions**:

1. Kiểm định `catalog.json` và xuất mới bộ CSV chuẩn Adobe Stock & Pond5.
2. Hiển thị sẵn **2 Prompt chuẩn điện ảnh của ngày hôm nay** ngay trong mục **Summary** của lần chạy.
3. *(Nếu đã gắn Secret `GDRIVE_TOKEN_JSON`)* Tự kéo clip 1080p mới từ thư mục Google Drive `Flow-Pro-Studio / 01-Inbox-Clips`.
4. *(Nếu đã gắn Secret `GEMINI_API_KEY`)* Tự động gọi Google GenAI / Veo API bằng hạn mức Gemini API đi kèm gói Google AI Pro để tạo clip tự động.
5. Tự chạy QC 1080p, chuẩn hóa H.264, tạo vòng lặp mượt (`seamless loop`), đóng gói sản phẩm **Gumroad/Etsy ZIP + ảnh bìa preview + bài bán hàng tiếng Anh**, và dựng **video YouTube Pomodoro 1 giờ kèm âm thanh không bản quyền + Thumbnail 1280×720**.
6. *(Nếu đã gắn Secret `YOUTUBE_TOKEN_JSON`)* Tự động đăng video lên kênh YouTube của bạn bằng **YouTube Data API v3 chính thức** (kèm cờ `containsSyntheticMedia: true`).

## Cách kích hoạt chế độ tự động hoàn toàn (3 Secrets tùy chọn)

Vào **Settings → Secrets and variables → Actions → New repository secret** và thêm các khóa bạn muốn bật:

| Secret | Tác dụng | Cách lấy |
| :--- | :--- | :--- |
| `GEMINI_API_KEY` | Tự động tạo video bằng hạn mức Gemini API đi kèm gói Google AI Pro | Vào [aistudio.google.com](https://aistudio.google.com) → Claim monthly Google AI Pro credits → Create API key |
| `YOUTUBE_TOKEN_JSON` | Tự động đăng video + thumbnail lên kênh YouTube qua YouTube Data API v3 | Chạy 1 lần trên máy: `python3 youtube_upload.py auth --secrets client_secrets.json --token youtube_token.json` rồi dán nội dung file `youtube_token.json` |
| `GDRIVE_TOKEN_JSON` | Tự kéo clip từ `01-Inbox-Clips` và đẩy thành phẩm lên `02-Ready-Stock-And-Packs` / `03-Ready-YouTube` | Dán nội dung OAuth2 token JSON có quyền Google Drive API v3 |

## Quy trình 5 phút/ngày với tín dụng Web Google Flow (50 credit/ngày)

Do giao diện web `flow.google.com` không có API công khai:
1. Mở tab **Actions** (hoặc `PROMPTS_15_DAYS.txt` trong Google Drive `Flow-Pro-Studio`) lấy 2 prompt của ngày hôm nay.
2. Vào `flow.google.com` → chỉnh **`Output count = 1`**, chọn **Omni Flash 1.2 (8s)** → bấm **Upscale 1080p (Miễn phí)** → tải về đúng tên file (VD: `a01_cozy_cabin_fireplace.mp4`) thả vào Drive **`Flow-Pro-Studio / 01-Inbox-Clips`**.
3. Đến **00:15 hàng ngày** (hoặc bấm **Run workflow** ngay lập tức), GitHub Actions tự động xử lý toàn bộ phần hậu kỳ, CSV Stock, gói Gumroad và đăng YouTube.
