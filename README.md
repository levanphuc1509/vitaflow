# VitaFlow

VitaFlow is a Flask-based gym management platform for members, coaches, and managers. It provides one responsive web application for desktop and mobile browsers. A separate native mobile application may be developed later; no Capacitor project is included in this repository.

## Features

- Role-specific member, coach, and manager experiences with server-side access controls.
- Class schedules, bookings, check-ins, QR attendance, memberships, messaging, and rewards.
- Member progress and nutrition planning with an offline fallback and optional Gemini integration.
- Responsive PC and mobile web interfaces served by one Flask backend.

## Project layout

| Path | Purpose |
|---|---|
| [`vitaflow_web/`](./vitaflow_web/) | The single Flask application, responsive web UI, migrations, tests, and server launcher |
| [`vitaflow_web/docs/`](./vitaflow_web/docs/) | Deployment and UI reference documentation |

## Run locally (Windows PowerShell)

```powershell
cd vitaflow_web
py -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
python app.py
```

Open [http://127.0.0.1:5000](http://127.0.0.1:5000). The default database remains `vitaflow_web/instance/vitaflow.db`; do not rename, reset, or replace it when running against existing data. For setup and deployment details, see the [application guide](./vitaflow_web/README.md) and [deployment guide](./vitaflow_web/docs/DEPLOY.md).

To open the responsive site on a phone on the same Wi-Fi, run `.\CHAY_SERVER.ps1` or `CHAY_SERVER.bat` from `vitaflow_web`.

## Tests

Run from `vitaflow_web`. Tests and smoke scripts should use temporary databases, never the application database.

```powershell
python -m pytest
python smoke_test.py
python smoke_test_mobile.py
python smoke_test_store.py
```

## Privacy and safety

Development mode creates demo accounts and sample data. They are for local testing only; never commit `.env` files, credentials, member data, or database backups. VitaFlow is under development and is not a substitute for professional medical or nutrition advice.

## More documentation

- [Application guide](./vitaflow_web/README.md)
- [Deployment guide](./vitaflow_web/docs/DEPLOY.md)
- [Responsive UI mapping](./vitaflow_web/docs/UI_MOBILE_MAPPING.md)
- [Store listing notes for possible future native clients](./vitaflow_web/docs/STORE_LISTING.md)

## License

No license has been selected yet. Until a license is added, do not assume the code is available for reuse or redistribution.
