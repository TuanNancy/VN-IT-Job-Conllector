# Vấn Đề Dataset Cũ Và Quyết Định Thu Hẹp Scope

**Thời điểm số liệu:** 2026-07-14
**Nguồn số liệu:** `data/reports/20260714_legacy_web_app_migration_quality.csv` và `data/reports/20260714_web_app_salary_v15_fixed_usd_model_quality.csv`

## 1. Bài Toán Ban Đầu

Mục tiêu ban đầu là xây dựng dataset lương cho các công việc CNTT tại Việt Nam. Tuy nhiên, dữ liệu thu thập ban đầu bao gồm quá nhiều nhóm nghề có bản chất công việc và cấu trúc lương khác nhau.

Dataset cũ có:

- 1,562 records.
- 1,333 URL unique.
- 229 records trùng URL.
- 1,508 records có trường `salary_raw`.

Việc có nhiều record hoặc có trường salary không đồng nghĩa toàn bộ dữ liệu có thể dùng chung cho một bài toán dự đoán lương.

## 2. Vấn Đề: Dữ Liệu CNTT Quá Rộng

Dataset cũ không chỉ chứa Web/App Software Development. Nó còn bao gồm nhiều role CNTT khác như:

- Data Engineer, Data Scientist, Machine Learning.
- DevOps, SRE, Infrastructure, System Engineer.
- Security Engineer, Blue Team, IT Compliance.
- QA, QC, Tester, Automation Test.
- Business Analyst, Product/Project Manager, Consultant.
- ERP/Odoo, Embedded/Firmware, Game, IoT hardware.

Ví dụ từ dữ liệu cũ:

- `Chuyên Gia xây dựng mô hình phát hiện gian lận`.
- `Senior IT Compliance Specialist`.
- `DevOps Engineer (CI/CD, Kubernetes, Python, Terraform)`.
- `Middle Data Engineer (SQL/Data Warehousing/Python)`.

Các role trên vẫn có thể chứa skill như Python, SQL, Docker hoặc Kubernetes. Tuy nhiên, skill giống nhau không làm cho chúng trở thành cùng một thị trường lao động với Backend, Frontend hoặc Mobile Developer.

Nếu đưa tất cả role này vào cùng một Linear Regression, model có nguy cơ học sự khác biệt giữa Data, DevOps, Security, QA và Software Development thay vì học các yếu tố ảnh hưởng đến lương của Web/App Developer.

## 3. Bằng Chứng Dataset Bị Loãng

Sau khi migrate và áp dụng scope rule cho dữ liệu cũ:

- 1,147 / 1,562 records không có `job_family` Web/App rõ ràng.
- 734 records bị loại bởi hard exclusion.
- 460 records bị loại vì title không thể hiện rõ developer, engineer hoặc software-development semantics.

Điều này cho thấy vấn đề chính của dataset cũ không chỉ là thiếu dữ liệu. Dataset có nhiều dữ liệu, nhưng phần lớn không cùng scope với bài toán nghiên cứu.

## 4. Vấn Đề Chất Lượng Salary

Salary trong dữ liệu cũ không đồng nhất và chưa thể dùng trực tiếp làm target cho model:

- Chỉ 597 records có salary numeric.
- Chỉ 554 records có salary comparable trước khi áp dụng scope Web/App nghiêm ngặt.
- 283 records có salary dạng negotiable.
- 965 records không parse được salary numeric.
- Currency và salary period có thể thiếu hoặc không nhất quán.

Vì vậy, điều kiện `salary_raw` không rỗng là không đủ. Một salary record chỉ được đưa vào model khi có numeric value, currency rõ ràng, period rõ ràng và có thể so sánh được với các record khác.

## 5. Quyết Định Thu Hẹp Scope

Để giảm nhiễu và tạo dataset nhất quán hơn, bài toán được giới hạn thành **Web/App Software Development salary dataset**.

### Role được giữ lại

- Backend, Frontend, Fullstack, Software Developer, Web Developer.
- Mobile: Android, iOS, Flutter, React Native.
- Application Developer hoặc Application Engineer.
- Developer hoặc Engineer có framework/language rõ ràng:
  - Java/Spring.
  - .NET/C#/ASP.NET.
  - PHP/Laravel.
  - Python/Django/FastAPI/Flask.
  - JavaScript/TypeScript/Node.js/NestJS/Express.
  - React/Next.js, Vue/Nuxt, Angular.
  - Go/Golang, Ruby/Rails, Kotlin, Swift.
  - Flutter/Dart, WordPress, Shopify.

### Role bị loại

- QA, QC, Tester, Automation Test.
- DevOps, SRE, Infrastructure, System/Network/Support.
- Data, AI hoặc ML-only.
- BA, Product Manager, Project Manager, Sales, Consultant, Designer.
- Embedded, Firmware, Game, ERP/Odoo, PLC, IoT hardware.
- Manager hoặc Architect thuần quản lý.

Hard exclusion luôn được ưu tiên. Ví dụ, `QA Automation Engineer`, `Data Engineer`, `Embedded Software Engineer` và `DevOps Engineer` vẫn bị loại dù title có chứa từ `Engineer` hoặc một language/framework.

## 6. Cách Xử Lý Dữ Liệu Cũ

- Raw data cũ được giữ nguyên để bảo toàn dữ liệu gốc và khả năng audit.
- Mỗi record được gắn `scope_status`, `job_family`, `matched_patterns`, `rejection_reason` và `title_scope_version`.
- Chỉ record có `scope_status = accepted` được phép đi vào dataset model.
- URL được canonicalize và deduplicate để tránh train nhiều lần trên cùng một job posting.
- Salary được normalize thành minimum, maximum, currency, period và parse status.
- USD/monthly chỉ được đưa vào model sau khi quy đổi theo policy cố định `26,000 VND/USD`; VND/monthly gốc vẫn được giữ nguyên provenance.

## 7. Kết Quả Hiện Tại

Sau scope filtering, salary normalization và strict URL deduplication:

- Có 109 unique model rows.
- Có 50 records VND/monthly gốc.
- Có 59 records USD/monthly được quy đổi sang VND theo policy dự án.
- Ngưỡng tối thiểu để train Linear Regression là 500 unique salary-comparable records.

Dataset hiện tại phù hợp để kiểm tra pipeline, kiểm tra schema và thực hiện exploratory data analysis (EDA). Dataset chưa đủ để train và đánh giá Linear Regression có ý nghĩa thống kê.

## 8. Kết Luận Trình Bày

> Dataset ban đầu phản ánh thị trường CNTT nói chung, nhưng bài toán nghiên cứu cần tập trung vào thị trường Web/App Software Development. Do khác biệt lớn giữa Data, DevOps, Security, QA, ERP và Software Development, scope filtering là bước bắt buộc để giảm nhiễu, tạo target salary nhất quán và giúp Linear Regression có ý nghĩa hơn. Sau khi làm sạch theo scope, số mẫu giảm đáng kể; đây là bằng chứng rằng cần tiếp tục crawl đúng nhóm role mục tiêu thay vì mở rộng không kiểm soát toàn bộ nghề CNTT.
