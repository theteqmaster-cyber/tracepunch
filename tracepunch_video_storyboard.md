# TracePunch — 2-Minute Google Vids Production Storyboard

This storyboard maps your full 2-minute speaker script directly into scenes inside **Google Vids**, matching each spoken section with custom visual assets, on-screen callouts, and background music settings.

---

## 1. Visual Assets (Ready to Upload)

Download these 4 generated 16:9 visuals and upload them into Google Vids via the **Uploads** button on the right toolbar:

### Visual Asset 1: The Handheld Field Node ($27 Hardware)
![TracePunch Handheld Scanner Node](/home/mphatic/.gemini/antigravity-ide/brain/fb4d97bb-91de-485e-bc8f-fdcea48d4cbb/tracepunch_handheld_node_1790259140158.jpg)

---

### Visual Asset 2: Physical Laminated QR Punch Cards
![Laminated Agricultural QR Punch Cards](/home/mphatic/.gemini/antigravity-ide/brain/fb4d97bb-91de-485e-bc8f-fdcea48d4cbb/tracepunch_qr_cards_1790259170623.jpg)

---

### Visual Asset 3: System Architecture Diagram (Tier 1 & Tier 2)
![TracePunch Technical System Architecture](/home/mphatic/.gemini/antigravity-ide/brain/fb4d97bb-91de-485e-bc8f-fdcea48d4cbb/tracepunch_architecture_1790259241628.jpg)

---

### Visual Asset 4: Co-op Hub & Cloud Audit Sync
![Cooperative Aggregation Hub and Laptop Dashboard](/home/mphatic/.gemini/antigravity-ide/brain/fb4d97bb-91de-485e-bc8f-fdcea48d4cbb/tracepunch_coop_hub_1790259206888.jpg)

---

## 2. Audio & Music Setup in Google Vids

1. **Voiceover Tab (Right Panel):**
   - Click **Voiceover** on the right menu.
   - Choose **Upload audio** (if you recorded your voice) or select one of the high-fidelity narration voices (e.g., *Studio / Professional Narrator*).
   - Paste the script chunks scene by scene so the slide lengths automatically match your audio.
2. **Music Tab (Right Panel):**
   - Click **Music**.
   - Filter by: **Corporate**, **Tech**, or **Subtle Ambient**.
   - Recommended track styles: *Light pulse, acoustic minimal, or modern innovation*.
   - Ensure **auto-ducking** is enabled so the music naturally sits under the spoken voice.

---

## 3. Scene-by-Scene Timeline (2-Minute Cut)

### Scene 1: Introduction & The Problem (0:00 – 0:18)
* **Spoken Script:**  
  > *"Hello, we are Team TracePunch from Zimbabwe. Smallholder farmers in GLOBALG.A.P. Option 2 group certification must prove every pesticide, fertilizer, and harvest activity at plot level. But current tools require smartphones, literacy, and internet — which they don't have. Paper is unverifiable. One gap fails the whole group."*
* **Visual:**  
  - Search **Stock** in Google Vids for: *"African farming smallholder"* or *"crop inspection agriculture"*.
* **On-Screen Text Overlay (Title Card):**
  - **Header:** `TracePunch: Zimbabwe Smallholder Provenance`
  - **Badge:** `The Problem: Paper Records Fail Group Audits`

---

### Scene 2: Solution Overview (0:18 – 0:30)
* **Spoken Script:**  
  > *"Our solution is TracePunch: an offline-first QR Punch Card Provenance System with two tiers."*
* **Visual:**  
  - Use **Visual Asset 3 (System Architecture Diagram)**.
* **On-Screen Text Overlay:**
  - `Two-Tier Offline Provenance System`
  - Bullet 1: `Tier 1: Field Capture (100% Offline)`
  - Bullet 2: `Tier 2: Co-op Aggregation Hub`

---

### Scene 3: Tier 1 Field Cards & Hardware (0:30 – 0:52)
* **Spoken Script:**  
  > *"Tier 1 is Field Capture. Each farmer gets durable laminated QR cards representing their registered plots, water sources, approved inputs, and activities, with familiar icons. The device is a low-cost field node built on Raspberry Pi Pico, a 2D scanner, DS3231 RTC, MicroSD, and battery."*
* **Visual:**  
  - Split layout or cut: First show **Visual Asset 2 (Laminated QR Cards)**, then cut to **Visual Asset 1 (Handheld Field Scanner)**.
* **On-Screen Callout:**
  - `Zero Literacy Barrier: Familiar Icon QR Cards`
  - `Node BOM: $27 (Pico + 2D Scanner + RTC + MicroSD)`

---

### Scene 4: Instant Cryptographic Hashing (0:52 – 1:08)
* **Spoken Script:**  
  > *"The farmer just points and scans. The Pico gets the time, links it to the previous record via SHA-256 hash, and saves it. Immediate LED and buzzer feedback. 100% offline."*
* **Visual:**  
  - Zoom into the green status LED on **Visual Asset 1 (Handheld Node)**.
* **On-Screen Graphic / Badge:**
  - `✔ GREEN LED = Instant Verification`
  - `SHA-256 Offline Hash Chain (Tamper-Proof Ledger)`

---

### Scene 5: Tier 2 Co-op Aggregation & Tamper Alert (1:08 – 1:32)
* **Spoken Script:**  
  > *"Tier 2 is Co-op Aggregation. Back at the collection point, nodes transfer data to a Raspberry Pi 4 hub over USB. The hub recalculates and validates the hash chain — this is our bonus tamper detection. Modified records are detected instantly and an audit alert is generated for the manager. Valid records are grouped under a unified Batch_ID."*
* **Visual:**  
  - Use **Visual Asset 4 (Co-op Hub & Laptop Audit Sheet)**.
* **On-Screen Banner:**
  - `Automatic Tamper Detection Engine`
  - `Invalid Hash = Instant Audit Alert | Valid = Unified Batch_ID`

---

### Scene 6: Cloud Batch-Sync & Global Reach (1:32 – 1:45)
* **Spoken Script:**  
  > *"Finally, when 4G is available, the hub batch-syncs to Google Sheets and Drive via Apps Script."*
* **Visual:**  
  - Focus on the Google Sheets dashboard on the laptop in **Visual Asset 4**.
* **On-Screen Text:**
  - `Batch-Sync via Google Workspace & Apps Script`
  - `Real-Time Exporter Compliance Dashboard`

---

### Scene 7: Economics & Adaptability (1:45 – 1:58)
* **Spoken Script:**  
  > *"It costs only $27 per node, and one hub serves the whole cooperative. It scales by just printing new cards, and adapts to livestock or aquaculture by changing the icons."*
* **Visual:**  
  - Side-by-side: Node image + Card set.
* **Key Metric Highlights:**
  - `$27 Hardware Cost` | `1 Hub : 50+ Farmers` | `Scalable to Livestock & Fisheries`

---

### Scene 8: Closing & Call to Action (1:58 – 2:05)
* **Spoken Script:**  
  > *"TracePunch transforms a zero-literacy physical action into a verifiable digital audit trail. Thank you."*
* **Visual:**  
  - Clean branded outro slide with your project title and team name.
* **On-Screen Text:**
  - `TracePunch`
  - `Verifiable Provenance for Smallholder Cooperatives`
  - `Team TracePunch — Zimbabwe`
