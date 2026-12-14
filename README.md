# PowerGrid Electricity Billing & Payment Portal (Tailwind CSS + Role-Based FastAPI)

A complete, modular electricity billing & payment portal built with **Tailwind CSS** on the frontend and **Role-Based Access Control (RBAC)** FastAPI on the backend, separating the **Customer Self-Service Portal** and the **Admin Operations Console**.

## Key Features

### 1. Customer Portal (Public / Consumer Role)
- **Quick Bill Lookup:** Customers enter their **Service Number** (`SERV-101`, etc.) to view their account profile, current payable bill, and full billing ledger without needing an admin login.
- **Consolidated Carry-Forward Lock:** When a new bill is generated while a previous bill remains unpaid, the previous bill's **Pay** button is automatically locked and displays:
  > *"Pay the complete bill including this month's charges in the current bill."*
- **Settling Current Consolidated Bill:** Paying the latest consolidated bill automatically marks any carried-forward unpaid prior bills as **Settled (Consolidated)** with the same transaction reference.
- **Instant Online Payment & Tax Invoice:** Pay via UPI / NetBanking / Card simulation and download/print the official tax receipt.

### 2. Admin Console (Authenticated Admin Role)
- **Configurable Tariff & Billing Rules (`TariffConfig`):** Admins update the **Rate per Unit (₹/kWh)**, **GST Percentage**, **Fixed Meter Charge**, and **Overdue Late Penalty (%)** directly from the backend/UI, immediately affecting all newly generated bills.
- **Consumer Onboarding & Directory:** Register new consumers (`SERV-102`, etc.) with 12-digit Aadhaar validation and inspect consumer accounts.
- **Meter Reading & Bill Generation:** Enter units consumed to generate itemized monthly statements with live tariff and carry-forward preview.
- **Revenue & Collection Dashboard:** Real-time metrics for total consumers, units billed, collected revenue, and pending dues.

## Demo Credentials
- **Admin Login:** Username `admin` | Password `admin123`
- **Sample Consumer Service Number:** `SERV-101` (Ramesh Kumar)

## Quick Start

1. Open a terminal inside `backend/`:
   ```bash
   cd backend
   pip install -r requirements.txt
   uvicorn main:app --reload
   ```
2. Open `http://127.0.0.1:8000` in your browser.
