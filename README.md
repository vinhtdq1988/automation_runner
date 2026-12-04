# wsx · Master Runner

`wsx` chạy tuần tự quy trình Spec Kit. Công cụ lưu trạng thái, kiểm tra đầu ra và chờ người phụ trách duyệt đặc tả và kế hoạch trước khi chuyển bước.

## Chạy thử wsx trên Windows

Ví dụ này dùng PowerShell và dữ liệu mô phỏng. Bạn cần Python 3.12 trở lên, Git và OpenSSH có hỗ trợ `ssh-keygen -Y sign`. Chạy lệnh từ thư mục gốc của repo.

### 1. Cài wsx

Nếu `.venv` đã có `wsx`, chuyển sang bước 2. Khi tạo môi trường mới, kiểm tra `python --version` để chắc chắn PowerShell đang dùng Python 3.12 trở lên.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e .
.\.venv\Scripts\wsx.exe --help
```

### 2. Tạo và khởi chạy tác vụ mẫu

```powershell
.\.venv\Scripts\python.exe -m tests.fixtures.wsx_demo --root .venv/wsx-demo --scenario happy-path
.\.venv\Scripts\wsx.exe --state-dir .venv/wsx-demo/state start --task .venv/wsx-demo/task.json --run-id demo
```

Giữ cửa sổ này mở khi thấy `run_id` là `demo`. Nếu muốn chạy lại từ đầu, dùng thư mục mẫu mới và thay đường dẫn tương ứng trong các lệnh.

### 3. Duyệt đặc tả và kế hoạch

Mở cửa sổ PowerShell thứ hai tại cùng thư mục gốc và xem trạng thái.

```powershell
$wsx = ".\.venv\Scripts\wsx.exe"
$demo = ".venv/wsx-demo"
& $wsx --state-dir "$demo/state" status --run demo
```

Khi `state` là `awaiting_review` và `step_id` là `review-spec`, đọc các tệp trong `target.paths` dưới `.venv/wsx-demo/repo/`. Nếu đồng ý, xuất yêu cầu, ký bằng khóa mẫu và nộp chữ ký.

```powershell
$request = "$demo/review-spec.json"
& $wsx --state-dir "$demo/state" request --run demo --action approve --out $request
ssh-keygen -Y sign -f "$demo/owner_key" -n wsx-control $request
& $wsx --state-dir "$demo/state" submit --request $request --signature "$request.sig"
```

Chạy lại `status` cho đến khi lượt chờ ở `review-plan`. Đọc các tệp kế hoạch trong `target.paths` rồi lặp lại khối lệnh trên với `$request = "$demo/review-plan.json"`.

### 4. Xem kết quả hoặc tiếp tục

- `completed` cho biết lượt đã hoàn tất. Xem đầu ra mẫu trong `.venv/wsx-demo/repo/specs/demo/`.
- Nếu tiến trình `start` bị gián đoạn, chạy `.\.venv\Scripts\wsx.exe --state-dir .venv/wsx-demo/state resume --run demo` trong cửa sổ đầu tiên. Dùng cửa sổ thứ hai nếu lượt cần duyệt tiếp.
- Nếu trạng thái là `handed_off`, đọc mục `handoff` trong kết quả `status` để biết lý do và việc cần xử lý.

Để chạy tác vụ thật, chuẩn bị môi trường Linux với hồ sơ `codex-linux` và quyết định thử nghiệm có chữ ký của người phụ trách. [Hướng dẫn cấu hình và nghiệm thu](specs/003-wsx-sequential-runner/quickstart.md#thử-nghiệm-với-tác-vụ-thực-tế) · [Tham chiếu lệnh wsx](specs/003-wsx-sequential-runner/contracts/cli.md)

## Đánh giá ý tưởng mới

1. Đọc [ý tưởng `wsx`](idea.txt) và [hiến chương dự án](.specify/memory/constitution.md) để nắm phạm vi và nguyên tắc điều phối.
2. Xem [báo cáo đối chiếu Spec Kit](specs/001-doi-chieu-spec-kit/report.md) và dùng [hướng dẫn nghiệm thu](specs/001-doi-chieu-spec-kit/quickstart.md) để kiểm tra các kết luận.
3. Để đánh giá ý tưởng mới trong Codex, mở repo rồi chạy các skill theo thứ tự `speckit-assess-intake` → `speckit-assess-research` → `speckit-assess-define` → `speckit-assess-shape` → `speckit-assess-decide`. Ví dụ, nhập `$speckit-assess-intake Đánh giá phương án tiếp tục tác vụ sau khi bị gián đoạn` trong phiên Codex. Dùng cùng một `slug` cho các bước sau. Hồ sơ được lưu trong `.specify/assessments/<slug>/`. Nếu kết luận là `go`, dùng `speckit-specify` để bắt đầu viết đặc tả trong `specs/`. [Hướng dẫn Assess](.specify/extensions/assess/README.md)

## Dùng quy tắc tiếng Việt với Claude

Khi bắt đầu phiên làm việc, yêu cầu Claude đọc và áp dụng [Claude.md](Claude.md) ở thư mục gốc. Ví dụ, nhập “Đọc `Claude.md` và áp dụng các quy tắc viết, giao tiếp cho phiên này”. Để Claude Code tự nạp quy tắc khi mở repo, dùng tên tệp `CLAUDE.md`. [Tài liệu Claude Code](https://code.claude.com/docs/en/overview)
