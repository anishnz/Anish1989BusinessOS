"""
Made-up data for "Install test data" (task 1.18, D-126).

Six test businesses with Nepali names (one for each pilot type), all at the
address the platform owner asked for: 2 White Street, Auckland City,
Auckland 1010, New Zealand. Customer emails use example.com (a name that can
never receive email). Nothing here belongs to a real person or business.
"""
from decimal import Decimal as D

EMAIL_DOMAIN = "anish1989.com.np"
ADDRESS = {"address": "2 White Street", "suburb": "Auckland City", "city": "Auckland", "postcode": "1010", "country": "New Zealand"}
FULL_ADDRESS = "2 White Street, Auckland City, Auckland 1010, New Zealand"


def role_email(role_slug: str) -> str:
    """roleas<role>@anish1989.com.np, for example roleasshopstaff@anish1989.com.np."""
    return f"roleas{role_slug.replace('_', '')}@{EMAIL_DOMAIN}"


# (first names, family name). Rotated per business so each business has different people.
PEOPLE = [
    ("Ram Bahadur", "Thapa"), ("Sita Kumari", "Sharma"), ("Hari Prasad", "Adhikari"), ("Gita", "Gurung"), ("Bikash", "Shrestha"),
    ("Sunita", "Rai"), ("Prakash", "Karki"), ("Anjali", "Magar"), ("Rajesh", "Poudel"), ("Kabita", "Tamang"),
    ("Suman", "Basnet"), ("Pooja", "Khadka"), ("Dipesh", "Bhandari"), ("Nirmala", "Lama"), ("Sanjay", "Maharjan"),
    ("Rina", "Thapa Magar"), ("Bishal", "Koirala"), ("Manisha", "Pandey"), ("Arjun", "Bista"), ("Sarita", "Ghimire"),
    ("Nabin", "Dahal"), ("Laxmi", "Bhattarai"), ("Kiran", "Joshi"), ("Puja", "Dhakal"), ("Ramesh", "Giri"),
    ("Samjhana", "Karki"), ("Binod", "Rana"), ("Kamala", "Neupane"), ("Sudip", "Acharya"), ("Asmita", "Pokharel"),
]

CUSTOMERS = [
    ("Bishnu Prasad", "Adhikari"), ("Durga", "Thapa"), ("Krishna", "Shrestha"), ("Saraswati", "Gurung"), ("Ganesh", "Tamang"),
    ("Parbati", "Rai"), ("Shyam", "Karki"), ("Radha", "Bhattarai"), ("Mohan", "Maharjan"), ("Sabina", "Lama"),
    ("Dinesh", "Khadka"), ("Usha", "Pokharel"), ("Bhim", "Bahadur KC"), ("Januka", "Dahal"), ("Pemba", "Sherpa"),
    ("Tara", "Joshi"),
]
CUSTOMER_TAGS = ["regular", "regular, wholesale", "halal", "festival orders", "new", "regular, Dashain", "", "office lunch"]
CUSTOMER_NOTES = [
    "Prefers pickup after 5 pm.", "Ring the bell, flat upstairs.", "Likes the meat cut small for curry.", "Orders every Friday.",
    "Pays by bank transfer.", "Ask about spice level.", "", "Allergic to peanuts (tell the kitchen).",
]

BUSINESSES = [
    {
        "slug": "test_butchery", "name": "Kathmandu Khasi Pasal", "industry": "butchery", "type": "Butchery",
        "ai_note": "All our goat and chicken is halal. Khasi is cut fresh every morning.",
        "categories": ["Khasi (goat)", "Kukhura (chicken)", "Lamb", "Pork and buff", "Ready to cook"],
        "products": [
            # name, category, unit, price, cost, min, step, search terms, description
            ("Khasi curry cut", 0, "kg", D("23.00"), D("15.50"), D("0.5"), D("0.5"), "goat curry cut, khasi ko masu, bakhra", "Fresh goat with bone, cut for curry."),
            ("Khasi leg (whole)", 0, "kg", D("26.50"), D("18.00"), D("1"), D("0.5"), "goat leg, khasi ko khutta", "Whole leg, about 2 to 3 kg."),
            ("Chicken curry cut", 1, "kg", D("12.90"), D("8.20"), D("0.5"), D("0.5"), "kukhura ko masu, chicken masu", "Skin off, cut small."),
            ("Chicken drumsticks", 1, "kg", D("10.50"), D("6.90"), D("0.5"), D("0.5"), "drumstick, khutta", ""),
            ("Lamb chops", 2, "kg", D("29.00"), D("21.00"), D("0.5"), D("0.5"), "lamb chop, bheda", "Trimmed loin chops."),
            ("Buff mince", 3, "kg", D("18.50"), D("12.00"), D("0.5"), D("0.5"), "buff keema, rango", "For momo and sekuwa."),
            ("Pork belly", 3, "kg", D("19.90"), D("13.50"), D("0.5"), D("0.5"), "bangur, pork", ""),
            ("Chicken sekuwa (marinated)", 4, "pack", D("14.00"), D("8.00"), D("1"), D("1"), "sekuwa, bbq", "500 g pack, Nepali spices."),
            ("Sukuti (dried meat) 250 g", 4, "pack", D("16.00"), D("9.50"), D("1"), D("1"), "sukuti, dried buff", ""),
            ("Chicken momo filling", 4, "pack", D("9.50"), D("5.20"), D("1"), D("1"), "momo masu", "Ready mixed, 1 kg."),
        ],
        # Stock (task 2.2): product number -> (received before the orders, warn at). After the orders, "low" is
        # counted down to its warning level and "out" is counted as 0, so the dashboard shows both.
        "stock": {0: (D("40"), D("8")), 1: (D("25"), D("5")), 2: (D("40"), D("8")), 3: (D("30"), D("6")), 4: (D("20"), D("5")),
                  5: (D("35"), D("8")), 6: (D("25"), D("5")), 7: (D("60"), D("10")), 8: (D("50"), D("10"))},
        "stock_low": 4, "stock_out": 8,
    },
    {
        "slug": "test_restaurant", "name": "Thamel Momo Ghar", "industry": "restaurant", "type": "Restaurant",
        "ai_note": "Momo are made fresh every morning. Spice level can be mild, medium or hot.",
        "categories": ["Momo", "Noodles and soup", "Thali", "Snacks", "Drinks"],
        "products": [
            ("Chicken momo (10 pieces)", 0, "each", D("15.00"), D("5.50"), D("1"), D("1"), "kukhura momo, chicken dumpling", "Steamed, with tomato achar."),
            ("Buff momo (10 pieces)", 0, "each", D("16.00"), D("6.00"), D("1"), D("1"), "buff momo", ""),
            ("Veg momo (10 pieces)", 0, "each", D("13.00"), D("4.00"), D("1"), D("1"), "veg momo, tarkari momo", "Cabbage, paneer and onion."),
            ("Jhol momo", 0, "each", D("17.00"), D("6.50"), D("1"), D("1"), "jhol, soup momo", "In sesame and tomato soup."),
            ("Chicken thukpa", 1, "each", D("16.50"), D("5.80"), D("1"), D("1"), "thukpa, noodle soup", ""),
            ("Chicken chowmein", 1, "each", D("15.50"), D("5.00"), D("1"), D("1"), "chowmein, chau chau", ""),
            ("Dal bhat set", 2, "each", D("19.90"), D("7.50"), D("1"), D("1"), "dal bhat, khana, thali", "Rice, dal, tarkari, achar and meat curry."),
            ("Sel roti (3 pieces)", 3, "each", D("7.00"), D("1.80"), D("1"), D("1"), "sel roti, selroti", ""),
            ("Masala chiya", 4, "each", D("4.50"), D("0.90"), D("1"), D("1"), "chiya, tea, masala tea", ""),
            ("Mango lassi", 4, "each", D("6.00"), D("1.50"), D("1"), D("1"), "lassi", ""),
        ],
        "stock": {0: (D("80"), D("15")), 1: (D("60"), D("15")), 2: (D("60"), D("10")), 7: (D("40"), D("10"))},
        "stock_low": 1, "stock_out": 7,
    },
    {
        "slug": "test_catering", "name": "Himalayan Bhoj Catering", "industry": "catering", "type": "Catering",
        "ai_note": "We cater for 20 to 300 people. Big events: please give 3 days notice.",
        "categories": ["Buffet (per person)", "Platters", "Desserts", "Staff and hire"],
        "products": [
            ("Dal bhat buffet (per person)", 0, "each", D("28.00"), D("11.00"), D("20"), D("1"), "bhoj, buffet, khana", "Minimum 20 people."),
            ("Newari khaja set (per person)", 0, "each", D("25.00"), D("9.50"), D("20"), D("1"), "newari khaja, samay baji", ""),
            ("Momo platter (50 pieces)", 1, "pack", D("75.00"), D("28.00"), D("1"), D("1"), "momo platter", "Chicken or veg."),
            ("Sekuwa platter", 1, "pack", D("85.00"), D("35.00"), D("1"), D("1"), "sekuwa", "For 10 people."),
            ("Kheer tray", 2, "pack", D("45.00"), D("12.00"), D("1"), D("1"), "kheer, rice pudding", "For 20 people."),
            ("Jeri and swari", 2, "pack", D("55.00"), D("18.00"), D("1"), D("1"), "jeri, swari, jalebi", ""),
            ("Serving staff (per hour)", 3, "each", D("45.00"), D("30.00"), D("2"), D("1"), "waiter, staff", "Minimum 2 hours."),
        ],
        "stock": {2: (D("40"), D("5")), 3: (D("40"), D("5")), 4: (D("30"), D("4"))},
        "stock_low": 3, "stock_out": 4,
    },
    {
        "slug": "test_events", "name": "Basantapur Utsav Events", "industry": "events", "type": "Events",
        "ai_note": "The hall has parking for 40 cars. Decoration set-up takes 2 hours.",
        "categories": ["Venue", "Decoration", "Music and photos"],
        "products": [
            ("Hall hire (per hour)", 0, "each", D("150.00"), D("60.00"), D("3"), D("1"), "hall, venue, bhawan", "Up to 150 guests."),
            ("Dashain party package", 0, "pack", D("1800.00"), D("900.00"), D("1"), D("1"), "dashain, party", "Hall, decoration and sound for 5 hours."),
            ("Tihar lights and decoration", 1, "pack", D("650.00"), D("250.00"), D("1"), D("1"), "tihar, deepawali, batti", ""),
            ("Wedding mandap", 1, "pack", D("1200.00"), D("500.00"), D("1"), D("1"), "bibaha, mandap", ""),
            ("DJ and sound (per hour)", 2, "each", D("120.00"), D("50.00"), D("2"), D("1"), "dj, music, geet", ""),
            ("Photography package", 2, "pack", D("900.00"), D("350.00"), D("1"), D("1"), "photo, video", "4 hours, 200 edited photos."),
        ],
        "stock": {2: (D("40"), D("3")), 3: (D("20"), D("2"))},  # decoration kits and mandap sets
        "stock_low": 2,
    },
    {
        "slug": "test_education", "name": "Sagarmatha Education Consultancy", "industry": "education_consultancy", "type": "Education consultancy",
        "ai_note": "We help with applications; Immigration New Zealand makes every visa decision. Never promise a visa.",
        "categories": ["Visa help", "Classes", "Advice"],
        "products": [
            ("Student visa application help", 0, "each", D("450.00"), D("120.00"), D("1"), D("1"), "visa, student visa", "We check your documents; Immigration NZ decides."),
            ("Document check", 0, "each", D("80.00"), D("20.00"), D("1"), D("1"), "document, check", ""),
            ("IELTS class (10 weeks)", 1, "each", D("600.00"), D("250.00"), D("1"), D("1"), "ielts, english class", ""),
            ("PTE practice test", 1, "each", D("45.00"), D("10.00"), D("1"), D("1"), "pte", ""),
            ("Course counselling (1 hour)", 2, "each", D("60.00"), D("15.00"), D("1"), D("1"), "counselling, salah", ""),
            ("Accommodation help", 2, "each", D("120.00"), D("30.00"), D("1"), D("1"), "flat, room, basne thau", ""),
        ],
    },
    {
        "slug": "test_jobs", "name": "Kaam Khoj Nepal Jobs", "industry": "jobs", "type": "Jobs",
        "ai_note": "Job adverts go live within one working day after we check them.",
        "categories": ["Job adverts", "Job seeker help"],
        "products": [
            ("Job advert (30 days)", 0, "each", D("99.00"), D("10.00"), D("1"), D("1"), "job ad, jagir", ""),
            ("Featured job advert", 0, "each", D("149.00"), D("15.00"), D("1"), D("1"), "featured, jagir", "Shown at the top for 30 days."),
            ("CV review", 1, "each", D("49.00"), D("10.00"), D("1"), D("1"), "cv, resume", ""),
            ("Interview practice (1 hour)", 1, "each", D("79.00"), D("20.00"), D("1"), D("1"), "interview", ""),
        ],
    },
]

# Task F.1: the FarmConnect test business (students and verification only; no shop data)
BUSINESSES.append({
    "slug": "test_farmconnect", "name": "Nepal Student FarmConnect NZ (test)", "industry": "student_community", "type": "Student community",
    "farmconnect_only": True,
})

COLLEGES = [("Test Institute of Technology", "Auckland"), ("Made-up College of Business", "Auckland"), ("Sample Polytechnic", "Tauranga")]

# (first, last, status) for made-up students; every status the verification queue shows
STUDENTS = [
    ("Aarati", "Shrestha", "approved"), ("Bimal", "Gurung", "approved"), ("Chandra", "Rai", "under_review"),
    ("Deepa", "Tamang", "under_review"), ("Ekraj", "Magar", "pending_documents"), ("Falgun", "Thapa", "rejected_doc"),
    ("Gaurav", "Karki", "expired"), ("Hira", "Lama", "suspended"), ("Indira", "Poudel", "pending_email"),
]
# Task F.5: six more VERIFIED students (student10..student15) for rides and jobs:
# (first, last, college index, weekly slots (weekday, start, end), desired weekly hours, preferred region index)
MORE_STUDENTS = [
    ("Jamuna", "Adhikari", 1, [(0, "08:00", "16:00"), (1, "08:00", "16:00")], "16", 1),
    ("Kiran", "Basnet", 2, [(2, "07:30", "15:30"), (5, "08:00", "14:00")], "14", 0),
    ("Laxmi", "Chhetri", 0, [(3, "09:00", "17:00")], "8", 2),
    ("Manish", "Dahal", 1, [(4, "08:00", "16:30"), (6, "08:00", "12:00")], "12.5", 1),
    ("Nabin", "Ghimire", 2, [(0, "12:00", "18:00"), (2, "12:00", "18:00")], "12", 3),
    ("Ojaswi", "Joshi", 0, [(1, "07:00", "15:00"), (3, "07:00", "15:00"), (5, "07:00", "13:00")], "22", 0),
]


# Task F.2: work regions, and for each approved student: weekly slots (weekday, start, end) and desired hours
REGIONS = ["Tauranga", "Te Puke", "Katikati", "Matamata"]
STUDENT_WEEKS = {
    0: ([(0, "08:00", "16:30"), (2, "08:00", "16:30"), (5, "07:30", "15:00")], "20"),
    1: ([(1, "09:00", "13:00"), (3, "09:00", "13:00"), (4, "12:00", "18:00"), (6, "08:00", "14:00")], "18.5"),
}


# Task F.3: a place that is only a trip start, routes, made-up farms (no phone numbers: they could be real), jobs and applications
TRIP_REGIONS = ["Auckland"]
ROUTES = [("Auckland", "Tauranga"), ("Auckland", "Te Puke")]
FARMS = [
    # (name, category, region, status, about)
    ("Kaimai Kiwifruit Orchard (test)", "kiwifruit", "Te Puke", "published", "A made-up kiwifruit orchard for testing."),
    ("Bay Avocado Grove (test)", "avocado", "Katikati", "published", "A made-up avocado grove for testing."),
    ("Sunny Berries (test)", "berries", "Tauranga", "published", "A made-up berry farm for testing."),
    ("Harbour Packhouse (test)", "packhouse", "Te Puke", "draft", "A made-up packhouse, not published yet."),
]
JOBS = [
    # (farm index, title, work type, start offset days, length days, verified_only, status, pay)
    (0, "Kiwifruit thinning (test)", "thinning", -10, 50, True, "published", "NZ$23.50 an hour"),
    (0, "Kiwifruit picking (test)", "picking", 30, 60, True, "published", "Piece rate per bin"),
    (1, "Avocado picking (test)", "picking", 14, 30, False, "published", "NZ$24 an hour"),
    (2, "Berry packing weekends (test)", "packing", 7, 90, False, "published", ""),
    (2, "Berry planting (test)", "planting", 40, 20, True, "draft", ""),
    (1, "Avocado pruning (test)", "pruning", -60, 30, True, "closed", "NZ$23.50 an hour"),
]
# (student number n: email student{n+1}, job index, final statuses after "applied")
APPLICATIONS = [(0, 0, ["under_review", "accepted"]), (1, 1, ["shortlisted"]), (1, 2, ["withdrawn"]), (2, 3, []),
                # task F.5: the new verified students
                (9, 1, []), (10, 2, ["shortlisted"]), (11, 3, ["under_review", "accepted"]), (12, 0, ["shortlisted"])]

# Task F.4: made-up drivers (student number n: email student{n+1}; made-up licence numbers and plates)
# (student, licence number, approved, car (make, model, year, colour, plate, seats, WoF in days))
DRIVERS = [
    (0, "ZZ000001", True, ("Toyota", "Corolla", 2015, "Silver", "TEST01", 4, 20)),  # WoF in 20 days: the reminder shows
    (1, "ZZ000002", False, ("Honda", "Fit", 2012, "Blue", "TEST02", 3, 200)),
    (9, "ZZ000010", True, ("Nissan", "Tiida", 2013, "White", "TEST10", 4, 180)),  # task F.5: a second approved driver
]

# Task F.5: rides (times in New Zealand time). Drivers and passengers are student numbers n (email student{n+1}).
# (driver, from, to, days from today or "soon" (in 8 hours), hour, seats, share per seat or None = free, job index or None,
#  bookings [(passenger, seats, what happens)], what happens to the ride: "open" | "cancelled" | "completed")
# Bookings: "accepted", "pending", "late_cancel" (accepted, then the passenger cancels within 12 hours),
#           "paid_bank" / "completed_not_paid" / "no_show" (on a completed ride)
TRIPS = [
    (0, "Auckland", "Te Puke", 5, 6, 3, "25", 0, [(1, 2, "accepted"), (9, 1, "accepted")], "open"),  # full: 3 of 3 seats
    (9, "Auckland", "Katikati", 4, 7, 4, None, 2, [(10, 1, "accepted"), (11, 1, "pending"), (12, 1, "pending")], "open"),
    (0, "Tauranga", "Te Puke", 3, 7, 2, None, None, [], "open"),
    (9, "Auckland", "Te Puke", "soon", None, 3, "20", 1, [(13, 1, "late_cancel"), (14, 1, "accepted")], "open"),
    (0, "Auckland", "Tauranga", 7, 6, 3, "20", None, [(13, 1, "accepted"), (14, 1, "pending")], "cancelled"),
    (0, "Auckland", "Tauranga", -5, 6, 3, "20", None,
     [(1, 1, "paid_bank"), (9, 1, "completed_not_paid"), (10, 1, "no_show")], "completed"),
]
TRIP_CANCEL_REASON = "Made-up reason: the car needs a repair."


def student_email(n: int) -> str:
    return f"student{n + 1}@farmconnect-test.example.com"


CONVERSATIONS = [
    [("in", "Namaste! Do you have khasi ko masu today?"), ("out", "Namaste dai! Yes, fresh goat came this morning. How much do you need?"),
     ("in", "2 kg curry cut, pickup at 5 pm please.")],
    [("in", "Hello, can you deliver to Auckland City on Saturday?"), ("out", "Yes, we deliver to 1010 between 4 and 7 pm. Fee $6, free from $120.")],
    [("in", "Dhanyabad for the order yesterday, it was very tasty!"), ("out", "Thank you didi! See you next week.")],
]

TICKETS = [
    ("The receipt printer prints blank pages", "Since this morning the counter printer prints empty receipts.", "problem", "high", "in_progress"),
    ("How do I add a new delivery area?", "We want to start delivering to Mount Roskill.", "question", "normal", "resolved"),
    ("Please add Nepali language to receipts", "Many customers ask for Nepali text on the receipt.", "request", "low", "new"),
]
TICKET_ANSWER = "Thank you, we are looking at it. We will update you today."

# Task F.8a: history for the FarmConnect dashboards. Completed rides on past Saturdays (6 am NZ time), by the two
# approved drivers (student numbers 0 and 9), on routes that the F.5 test rides do not use.
# (driver, from, to, weeks ago, seats, share per seat or None = free,
#  bookings [(passenger, seats, "completed" | "no_show", "paid" | "not_paid" | None for a free ride)])
HISTORY_TRIPS = [
    (0, "Auckland", "Katikati", 8, 3, "20", [(1, 1, "completed", "paid"), (10, 1, "completed", "paid")]),
    (9, "Auckland", "Tauranga", 7, 4, None, [(11, 1, "completed", None), (12, 2, "completed", None)]),
    (0, "Auckland", "Matamata", 6, 3, "25", [(1, 1, "completed", "paid"), (13, 1, "no_show", "not_paid")]),
    (9, "Auckland", "Matamata", 5, 4, "15", [(10, 1, "completed", "paid"), (14, 1, "completed", "not_paid"), (11, 1, "completed", "paid")]),
    (0, "Auckland", "Katikati", 4, 3, None, [(12, 1, "completed", None)]),
    (9, "Auckland", "Tauranga", 3, 4, "20", [(13, 2, "completed", "paid"), (1, 1, "completed", "paid")]),
    (0, "Auckland", "Matamata", 2, 3, "25", [(10, 1, "completed", "paid"), (11, 1, "no_show", "not_paid"), (14, 1, "completed", "paid")]),
]
# Weeks of older hours (4 to 6 weeks ago) for the first two students: (weekday, scheduled, actual)
HISTORY_HOURS = [(0, "8", "8"), (2, "8", "7.5"), (4, "6", "6")]
