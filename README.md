# wsx · Master Runner

`wsx` chạy tuần tự quy trình Spec Kit. Công cụ lưu trạng thái, kiểm tra đầu ra và chờ người phụ trách duyệt đặc tả và kế hoạch trước khi chuyển bước.

## Chạy thử wsx trên Windows

### Dùng extension VS Code

1. Từ `extensions/vscode-wsx/`, chạy `npm ci` và `npm run package`. Gói nằm tại `dist/vscode-wsx.vsix`.
2. Chọn **Install from VSIX...**, mở workspace tin cậy rồi chọn **wsx → Thiết lập wsx**. Chọn bản CLI có sẵn hoặc nguồn cài đã xác nhận.
3. Chuẩn bị fixture và khởi động `dispatch` theo mục hàng chờ bên dưới. Trong phần thiết lập, chọn `task.json` của fixture và thư mục `state` tương ứng. Chọn **Chạy mẫu**. [Hướng dẫn extension](extensions/vscode-wsx/README.md)

### Dùng PowerShell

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

## Vận hành hàng chờ trên host runner

1. Dùng một thư mục trạng thái chung cho các cửa sổ và một thư mục cha worktree do tài khoản runner quản lý. Ví dụ PowerShell sau tạo fixture trong một thư mục mới, với phiên mô phỏng kéo dài 15 giây.

   ```powershell
   $wsx = (Resolve-Path .venv/Scripts/wsx.exe).Path
   $demoRoot = Join-Path (Join-Path $env:LOCALAPPDATA 'Temp') "wsx-$([guid]::NewGuid())"
   .\.venv\Scripts\python.exe -m tests.fixtures.wsx_demo --root $demoRoot --scenario happy-path --session-seconds 15
   $stateDir = Join-Path $demoRoot 'state'
   $worktreeRoot = Join-Path $demoRoot 'worktrees'
   & $wsx --state-dir $stateDir configure-scheduler --max-sessions 2 --worktree-root $worktreeRoot
   & $wsx --state-dir $stateDir dispatch
   ```

2. Giữ `dispatch` trên host của runner. Khi cần tự khởi động lại, cấu hình trình quản lý tiến trình của host chạy cùng lệnh dưới tài khoản runner và lưu đầu ra để chẩn đoán. Mỗi kho có một `dispatch`. Các cửa sổ có thể đóng sau khi `enqueue` trả `accepted`. Yêu cầu đã lưu sẽ được mở khi đủ điều kiện và có slot.
3. Khi bảng báo **Điều phối chưa sẵn sàng**, chạy `wsx --state-dir <state-dir> scheduler-status` trên host. Nếu `dispatch_ready` là `false`, kiểm tra tiến trình và nhật ký, rồi khởi động lại `dispatch` nếu tiến trình đã dừng. Dùng `wsx --state-dir <state-dir> progress --run <run-id>` để xem lý do chờ hoặc chi tiết bàn giao của mã đã cấp. Nếu gửi lại cùng tác vụ sau khi mất phản hồi, dùng lại cùng `request_id`.
4. Đổi trần bằng `configure-scheduler` với cùng thư mục cha worktree. Trần áp dụng cho các phiên AI của cả `dispatch`, `start` và `resume` trong kho. Nếu trần mới thấp hơn số slot đang giữ, lệnh trả mã thoát `2` cùng `max_sessions_below_reserved` và giữ trần cũ. Đợi đủ phiên kết thúc rồi chạy lại. Gate và thời gian chờ duyệt không giữ slot.

### Chuyển đổi kho 003/004

1. Dừng mọi tiến trình ghi bằng CLI cũ. Hoàn tất các phiên cũ hoặc đối chiếu phiên và biên nhận với supervisor trước khi bật hàng chờ. Nếu CLI từ chối vì phiên cũ còn mở, xử lý phiên đó theo [hướng dẫn phục hồi 003](specs/003-wsx-sequential-runner/quickstart.md) rồi kiểm tra lại.
2. Khi đã xác nhận các điều kiện trên, dùng CLI mới chạy `configure-scheduler --max-sessions <n> --worktree-root <absolute-path> --legacy-writers-stopped` trên cùng kho. Từ thời điểm chuyển đổi, dùng CLI mới cho mọi tiến trình ghi. Kiểm tra lượt cũ theo mã gốc bằng `status`, `progress` và `review-snapshot` tại đích còn hiệu lực. Tiếp tục lượt cũ theo quyền đã cấp cho worktree cố định.

### Phê duyệt tác vụ thật qua hàng chờ

Với `enqueue`, người phụ trách ký pilot v2 bằng `ssh-keygen -Y sign -n wsx-pilot`. Quyết định ghi `schema_version: 2`, `decision: approve-pilot`, `owner`, hash của tác vụ nguồn, hồ sơ và workflow, cùng `base_commit`. `worktree_policy` ghi `kind: detached-per-run`, `root` trùng thư mục cha đã cấu hình và `allow_repeated_runs: true`. Lưu JSON tại `<state-dir>/pilot-approvals/<task_sha256>.json` và chữ ký cạnh tệp với hậu tố `.json.sig`. Runner kiểm tra quyền khi tiếp nhận, cấp worktree và mở hoặc phục hồi phiên. Luồng `start` với worktree cố định tiếp tục dùng `pilot-approval.json` theo pilot v1. [Hợp đồng pilot v2](specs/005-wsx-workflow-navigation/contracts/workflow-navigation.md#tiếp-nhận-và-điều-phối)

## Đánh giá ý tưởng mới

1. Đọc [ý tưởng `wsx`](idea.txt) và [hiến chương dự án](.specify/memory/constitution.md) để nắm phạm vi và nguyên tắc điều phối.
2. Xem [báo cáo đối chiếu Spec Kit](specs/001-doi-chieu-spec-kit/report.md) và dùng [hướng dẫn nghiệm thu](specs/001-doi-chieu-spec-kit/quickstart.md) để kiểm tra các kết luận.
3. Để đánh giá ý tưởng mới trong Codex, mở repo rồi chạy các skill theo thứ tự `speckit-assess-intake` → `speckit-assess-research` → `speckit-assess-define` → `speckit-assess-shape` → `speckit-assess-decide`. Ví dụ, nhập `$speckit-assess-intake Đánh giá phương án tiếp tục tác vụ sau khi bị gián đoạn` trong phiên Codex. Dùng cùng một `slug` cho các bước sau. Hồ sơ được lưu trong `.specify/assessments/<slug>/`. Nếu kết luận là `go`, dùng `speckit-specify` để bắt đầu viết đặc tả trong `specs/`. [Hướng dẫn Assess](.specify/extensions/assess/README.md)

## Dùng quy tắc tiếng Việt với Claude

Khi bắt đầu phiên làm việc, yêu cầu Claude đọc và áp dụng [Claude.md](Claude.md) ở thư mục gốc. Ví dụ, nhập “Đọc `Claude.md` và áp dụng các quy tắc viết, giao tiếp cho phiên này”. Để Claude Code tự nạp quy tắc khi mở repo, dùng tên tệp `CLAUDE.md`. [Tài liệu Claude Code](https://code.claude.com/docs/en/overview)
