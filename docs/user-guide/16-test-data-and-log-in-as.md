# 16. Test data, Log in as, and deleting safely

*User guide, chapter 16 · Last updated 2 December 2026*

**Who this is for:** the platform Super Admin (test data and Log in as). Section 16.5 (deleting) is for everyone.

## 16.1 What test data is

**Install test data** makes seven test businesses with made-up Nepali names, one for each pilot type:

| Business | Type | Web address (laptop) |
|---|---|---|
| Kathmandu Khasi Pasal | Butchery | `test-butchery.localhost` |
| Thamel Momo Ghar | Restaurant | `test-restaurant.localhost` |
| Himalayan Bhoj Catering | Catering | `test-catering.localhost` |
| Basantapur Utsav Events | Events | `test-events.localhost` |
| Sagarmatha Education Consultancy | Education consultancy | `test-education.localhost` |
| Kaam Khoj Nepal Jobs | Jobs | `test-jobs.localhost` |
| Nepal Student FarmConnect NZ (test) | Student community | `test-farmconnect.localhost` |

The FarmConnect test business has no shop data. It has three made-up colleges, four regions and nine made-up students, one in each step of verification (chapter 25). The verified students have weekly times, an exam exception and three weeks of hours, one entry marked as wrong (chapter 26). It also has four made-up farms (one draft, no phone numbers), six farm jobs (four open, one draft, one closed), two routes from Auckland and four applications in different steps (chapter 27). Student 1 is an approved driver with an approved car whose WoF runs out in about 20 days; student 2 is a driver waiting for a check, with a car waiting too (chapter 28). Licence numbers and plates are made up (ZZ…, TEST…). For rides (chapter 29) there are 15 students (student 1, 2 and 10 to 15 verified), two approved drivers (student 1 and student 10) and six rides: a full ride, a free ride with requests waiting, a ride leaving soon with a late cancel, an empty ride, a ride the driver cancelled, and a finished ride with paid, not paid and did-not-come passengers. Ten weeks of history (joins, checks, applications, hours and seven more finished rides) fill the dashboards (chapter 31). Students log in as `student1@farmconnect-test.example.com` to `student9@…` with the test password. Their "student IDs" are plain grey pictures, and no emails are sent.

Each one is at **2 White Street, Auckland City, Auckland 1010, New Zealand** and has:

- a user for **every role**, with a Nepali name;
- business details, pickup and delivery hours, closed days and delivery areas;
- categories and products (with prices, cost prices and Nepali search words);
- stock for the butchery, restaurant, catering and events products: a delivery, the orders taking stock, some waste, one product **Low** and one **Out of stock** (services such as visa help and job adverts are not counted);
- 16 customers (emails end with `@example.com`, which can never receive email);
- orders in every step: completed orders of the last days (for the dashboard), and open orders from Draft to Out for delivery. Four open orders are due today and two of them are late, so the order board has work on it (chapter 19);
- WhatsApp conversations and tickets;
- WhatsApp messages about the orders (confirmed, final price answered Yes, ready, on the way). They are **made up and were never sent**: test businesses never connect WhatsApp, because the made-up phone numbers could belong to real people;
- AI assistant settings and two made-up AI chats (one order the AI sent to confirm, one chat handed to staff). No AI key is saved, so the AI never answers there.
- a published website with made-up texts, and a draft with one change that is not published yet (chapter 22);
- star feedback for six completed orders (one low rating with a comment) and yesterday's daily summary, all **made up**. The summary email is switched off and no WhatsApp numbers are set, so a test business never sends the summary (chapter 20).

Test businesses are marked **Test business** in the business list. Real businesses are never changed.

## 16.2 The test logins

Every test login is `roleas` + the role name + `@anish1989.com.np`, for example:

| Role | Login |
|---|---|
| System Admin | `roleassystemadmin@anish1989.com.np` |
| Business Owner | `roleasbusinessowner@anish1989.com.np` |
| Shop Staff | `roleasshopstaff@anish1989.com.np` |
| AI Manager | `roleasaimanager@anish1989.com.np` |

The same logins exist in each test business; you choose the business by its web address. All test logins use the **same password**: the `DEMO_PASSWORD` line in the server's `.env` file. It is never shown on any page and never saved on GitHub.

- Test logins in test businesses do **not** ask for two-step verification.
- The platform test logins (`roleasplatformbillingadmin@…`, `roleasplatformsecurityadmin@…`, `roleasplatformsupportadmin@…`) work on the platform site and **must** set up two-step verification, because they can see every business. There is never a test Super Admin.

> **Note:** anyone who knows `DEMO_PASSWORD` can open the test businesses. Use a password that you do not use anywhere else, and remove the test data when you no longer need it.

## 16.3 Install and remove test data

1. On your laptop, add the line `DEMO_PASSWORD=your-test-password` to the `.env` file (your own password: at least 12 characters, not a common password and not only numbers, the same rules as real accounts), then restart the app. If it does not meet the rules, the import stops before making anything and says why.
2. Log in to the platform site as the Super Admin and click **Test data** at the top.
3. Click **Install test data**. It takes about 2 minutes; the page updates by itself until it says **Finished**.
4. Pick a business under **Test logins** to see its logins.

![The Test data page](images/test-data.png)

To start again, click **Remove test data**, answer the safety check (16.5), then install again. **Remove test data** deletes only the test businesses and the platform test logins.

The person who runs the server can do the same with `python manage.py install_test_data` and `python manage.py remove_test_data`.

## 16.4 Log in as (Super Admin only)

**Log in as** opens a business exactly as one of its users sees it. No password is needed.

1. On the platform site, open **Test data** (test businesses), or **Businesses and users** → a business (any business).
2. Click **Log in as** next to the person. For a **real** business, first write why (for example *Checking a printer problem for Sita*).
3. The business opens in the same browser tab. A **red bar** at the top says who you are logged in as.
4. Click **Back to Super Admin** in the red bar to come back. Your Super Admin login on the platform site stays open the whole time.

Rules:

- Only the Super Admin can use it. The link works once and only for 60 seconds.
- The session ends by itself after **60 minutes**.
- Both audit logs record it: the platform's (*security.login_as*) and the business's (*login_as_started* and *login_as_ended*, by "platform administrator").

## 16.5 Deleting safely (everyone)

Deleting cannot be undone, so every delete in the admin pages asks for more than one click:

1. The page lists what will be deleted.
2. Answer the **small sum**, for example *What is 4 + 7?*
3. The **Delete** button works only after **5 seconds**.
4. A last question asks *Delete permanently?* Click **OK**.

This applies to deleting one record, to **Delete selected**, and to the **Remove** buttons for integrations, web addresses and test data. A wrong answer, or clicking too fast, deletes nothing and shows why. Each sum works once; after 15 minutes the page needs a new sum.
