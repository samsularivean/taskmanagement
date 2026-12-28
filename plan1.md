Buatkan aplikasi web lengkap menggunakan Python (FastAPI atau Flask—pilih yang paling rapi dan mudah dijalankan) yang terhubung ke database PostgreSQL dengan konfigurasi berikut:
- Host: localhost (bisa di-override via environment variable / .env)
- Port: 5432
- Database: TASK
- User: postgres
- Password: Legian.2013

Keamanan & Kredensial:
- Gunakan file .env (dengan fallback nilai default di atas hanya untuk development lokal) dan .env.example.
- Gunakan parameterized query / ORM (SQLAlchemy 2.x atau psycopg3) agar aman dari SQL injection.
- Simpan password user aplikasi di tabel users menggunakan hashing aman (bcrypt atau argon2), bukan plaintext.
- Terapkan session/cookie autentikasi yang aman (HttpOnly, SameSite=Lax) serta proteksi route dashboard agar hanya user terlogin yang bisa mengakses.

Halaman & Fitur:
1. Login Page (/login):
   - Desain modern dengan efek glassmorphism (backdrop-filter blur, border tipis semi-transparan, kontras teks terjaga).
   - Form username/email & password, validasi error yang jelas, tombol show/hide password, dan redirect ke /dashboard setelah sukses.
   - Sediakan skrip/perintah seed user awal (misalnya admin) agar langsung bisa diuji.

2. Modern Dashboard (/dashboard):
   - Top Navbar bergaya glass (sticky/fixed, transparan dengan blur, shadow halus) berisi: logo/judul aplikasi, menu navigasi (Overview, Analytics, Users/Data, Settings), indikator status koneksi PostgreSQL, profil user, dan tombol Logout.
   - Konten utama: KPI cards (total user, status DB, aktivitas terbaru), 1 grafik interaktif (Chart.js atau ECharts), dan tabel data terhubung ke PostgreSQL dengan pagination/search.

Struktur & Output yang Diharapkan:
- Berikan struktur folder proyek yang jelas.
- Sertakan requirements.txt / pyproject.toml, skrip SQL atau migrasi tabel users & audit_logs (opsional), kode backend, template HTML/CSS/JS, serta langkah singkat cara menjalankan dan verifikasi koneksi ke database test Tambahkan modul CRUD "Pekerjaan Harian & Task Management" ke dalam aplikasi web Python (FastAPI/Flask) yang sudah terhubung ke database PostgreSQL (test, port 5432, user postgres).

1. Skema Database PostgreSQL:
   - Buat tabel daily_tasks dengan kolom:
     * id (SERIAL / UUID, Primary Key)
     * user_id (Foreign Key ke tabel users.id)
     * task_code (VARCHAR, unik, contoh: TSK-2026-001)
     * title (VARCHAR, wajib diisi)
     * description (TEXT, detail pekerjaan)
     * category (VARCHAR, misal: Operasional, Development, Meeting, Maintenance)
     * priority (ENUM/VARCHAR: Low, Medium, High, Urgent)
     * status (ENUM/VARCHAR: Backlog, To Do, In Progress, Review, Done, Blocked)
     * progress (INTEGER, 0–100)
     * start_date (DATE/TIMESTAMP)
     * due_date (DATE/TIMESTAMP)
     * completed_at (TIMESTAMP, nullable)
     * created_at & updated_at (TIMESTAMP)
   - Buat tabel task_workflows (riwayat alur kerja & perpindahan status):
     * id (Primary Key)
     * task_id (Foreign Key ke daily_tasks.id, ON DELETE CASCADE)
     * step_name (VARCHAR, tahapan alur kerja)
     * from_status (VARCHAR)
     * to_status (VARCHAR)
     * note (TEXT, catatan progres/hambatan)
     * updated_by (Foreign Key ke users.id)
     * created_at (TIMESTAMP)
   - Gunakan ORM (SQLAlchemy 2.x) atau parameterized query (psycopg3) serta sertakan skrip migrasi/DDL SQL dan data seed awal (minimal 5–8 contoh task harian).

2. Fitur CRUD & Logika Bisnis:
   - *Create (/tasks/new atau modal form):* Form input pekerjaan harian lengkap dengan judul, deskripsi, kategori, prioritas, tanggal mulai (start date), tenggat waktu (due date), status awal, dan opsi menambahkan langkah-langkah alur kerja (workflow steps).
   - *Read (/tasks & /tasks/{id}):*
     * Tampilan Daftar/Tabel dengan fitur pencarian (search), filter berdasarkan status, prioritas, kategori, dan rentang tanggal, serta pagination.
     * Tampilan Papan Kanban (Board View) berdasarkan kolom status (To Do, In Progress, Review, Done).
     * Halaman Detail Task berisi informasi lengkap, indikator progres, *Timeline vertikal* (kronologi perubahan status & catatan), dan daftar alur kerja.
   - *Update (/tasks/{id}/edit & quick status update):*
     * Edit detail pekerjaan dan persentase progres.
     * Fitur ubah status cepat (quick status change) yang secara otomatis mencatat riwayat baru ke tabel task_workflows dan mengisi completed_at jika status berubah menjadi Done.
   - *Delete (/tasks/{id}/delete):* Konfirmasi sebelum menghapus task (menggunakan soft delete atau hapus permanen beserta riwayatnya).

3. Antarmuka & Integrasi Glassmorphism:
   - Tambahkan menu *Pekerjaan Harian / Tasks* pada top navbar bergaya glass yang sudah ada.
   - Gunakan desain glassmorphism konsisten pada kartu task, modal form input, badge status berwarna (dengan kontras teks yang jelas), dan panel timeline vertikal.
   - Sediakan tampilan timeline visual sederhana (seperti Gantt bar ringan atau daftar tanggal mulai–selesai dengan indikator keterlambatan/overdue).
   - Pastikan seluruh endpoint dan halaman terproteksi oleh sesi login.

4. Output yang Diharapkan:
   - Pembaruan struktur folder & model database (daily_tasks, task_workflows).
   - Route/controller backend lengkap (API JSON + render template HTML).
   - Template HTML/CSS/JS untuk halaman Daftar Task, Kanban Board, Form Tambah/Edit, dan Detail Timeline.
   - Skrip SQL/seed data dan langkah verifikasi fitur CRUD.