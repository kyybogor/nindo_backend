## Instalasi & Menjalankan Backend

### Prasyarat
- **Python 3.13** (disarankan `3.13.15`)

1. **Clone repository**
   ```bash
   git clone https://github.com/kyybogor/nindo_backend.git
   cd nindo_backend
   ```

2. **Buat dan aktifkan virtual environment**
   - **Windows (PowerShell):**
     ```powershell
     python -m venv venv
     .\venv\Scripts\Activate.ps1
     ```
   - **Linux / macOS:**
     ```bash
     python3 -m venv venv
     source venv/bin/activate
     ```

3. **Install dependencies**
   ```bash
   pip install -r requirements.txt
   ```

4. **Jalankan migrasi database**
   ```bash
   python manage.py migrate
   ```

5. **Jalankan server**
   ```bash
   python manage.py runserver 0.0.0.0:8000
   ```
   Server akan berjalan di `http://127.0.0.1:8000/` (atau bisa diakses lewat IP lokal pada port `8000`).

