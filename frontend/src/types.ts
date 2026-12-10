export interface Mfa {
  required: boolean;
  enabled: boolean;
  verified: boolean;
  setup_required: boolean;
  backup_codes_remaining: number;
}

export interface AuthState {
  user: { id: number; email: string; first_name: string; last_name: string; is_staff: boolean };
  mfa: Mfa;
  /** Set while the platform's Super Admin uses "Log in as" (task 1.18). */
  login_as?: { by: string; stop_url: string } | null;
}

export interface MyPermissions {
  permissions: string[];
  usable: string[];
  business: { name: string; id: string } | null;
}

export interface Page<T> {
  count: number;
  next: string | null;
  previous: string | null;
  results: T[];
}

export interface OrderLine {
  id: number;
  product: number;
  product_name: string;
  unit: "kg" | "each" | "pack";
  unit_price: string;
  quantity: string;
  final_quantity: string | null;
  effective_quantity: string;
  note: string;
  line_total: string;
}

export interface OrderEvent {
  from_status: string;
  to_status: string;
  note: string;
  actor_email: string;
  at: string;
}

/** A WhatsApp message to the customer about an order (task 2.3). */
export interface OrderMessage {
  id: number;
  kind: string;
  label: string;
  status: "queued" | "sent" | "failed" | "skipped";
  result: string;
  via: "" | "message" | "template";
  is_open: boolean;
  answer: "" | "yes" | "no";
  created_at: string;
  sent_at: string | null;
  answered_at: string | null;
}

export interface Order {
  id: number;
  number: number;
  status: string;
  status_label: string;
  next_statuses: string[];
  channel: string;
  customer: number | null;
  customer_name: string;
  customer_phone: string;
  fulfilment: "pickup" | "delivery";
  due_at: string | null;
  due_until: string | null;
  due_text: string;
  delivery_address: string;
  delivery_suburb: string;
  delivery_postcode: string;
  delivery_area: number | null;
  delivery_area_name: string;
  delivery_fee: string;
  notes: string;
  lines: OrderLine[];
  estimated_total: string;
  total: string;
  gst_total: string;
  is_paid: boolean;
  payment_method: string;
  paid_at: string | null;
  created_at: string;
  events?: OrderEvent[];
  warnings?: string[];
  messages?: OrderMessage[];
  feedback?: { status: string; status_label: string; stars: number | null; comment: string; note: string; asked_at: string | null; answered_at: string | null } | null;
  left_out?: string[];
}

export interface DeliveryArea {
  id: number;
  name: string;
  fee: string;
  minimum_order: string;
  free_over: string | null;
  postcodes: string[];
  suburbs: string[];
}

export interface FulfilmentInfo {
  pickup_enabled: boolean;
  delivery_enabled: boolean;
  pickup_slot_minutes: number;
  delivery_slot_minutes: number;
  lead_minutes: number;
  days_ahead: number;
  areas: DeliveryArea[];
}

export interface Slot {
  kind: "pickup" | "delivery";
  start: string;
  end: string;
  label: string;
  taken: number;
  capacity: number;
  full: boolean;
  past: boolean;
  too_soon: boolean;
}

export interface SlotDay {
  kind: "pickup" | "delivery";
  date: string;
  enabled: boolean;
  closed: boolean;
  closed_reason: string;
  slots: Slot[];
}

export interface Product {
  id: number;
  sku: string;
  name: string;
  category_name: string;
  unit: "kg" | "each" | "pack";
  price: string;
  gst_amount: string;
  min_quantity: string;
  quantity_step: string;
  is_available: boolean;
  /** Stock (task 2.2): only when "Count stock" is on. */
  track_stock?: boolean;
  stock_quantity?: string;
  low_stock_level?: string | null;
  stock_state?: "not_counted" | "below_zero" | "out" | "low" | "ok";
  stock_text?: string;
}

export interface StockMovement {
  id: number;
  reason: string;
  reason_label: string;
  change: string;
  quantity_after: string;
  order_number: number | null;
  note: string;
  actor_email: string;
  at: string;
}

export interface Customer {
  id: number;
  name: string;
  phone: string;
  email: string;
  address?: string;
  tags: string;
  marketing_consent: boolean;
  last_order?: { id: number; number: number } | null;
}

/** A chat the AI handed to staff that nobody picked up yet (task 2.5). */
export interface WaitingChat {
  conversation: number;
  customer_name: string;
  customer_phone?: string;
  reason: string;
  since: string;
  unread_count?: number;
}

export interface Conversation {
  id: number;
  customer_name: string;
  customer_phone: string;
  status: "open" | "closed";
  unread_count: number;
  last_message_at: string | null;
  last_message_preview: string;
  can_reply_freely: boolean;
  assigned_to_email: string;
  messages?: Message[];
}

export interface Message {
  id: number;
  direction: "in" | "out";
  kind: string;
  text: string;
  status: string;
  error: string;
  sent_by_email: string;
  bot?: boolean;
  created_at: string;
}

/** Is the AI assistant answering a chat, or are staff? (task 2.4) */
export interface ChatAI {
  ai_on: boolean;
  state: "off" | "answering" | "staff";
  reason: string;
  since: string | null;
  order_number: number | null;
}

export interface Dashboard {
  date: string;
  sales: { total: string; gst: string; count: number; unpaid: string; average: string; change: { before: string; difference: string; percent: number | null } };
  orders: { count: number; change: { before: number; difference: number; percent: number | null } };
  week: { date: string; label: string; total: string; is_today: boolean }[];
  week_total: string;
  top_products: { product_id: number; name: string; unit: string; sales: string; quantity: string; orders: number }[];
  attention: { status: string; label: string; count: number }[];
  pickups_due_today: number;
  deliveries_due_today: number;
  low_stock?: { product_id: number; name: string; unit: string; state: string; state_text: string; stock: string; warn_at: string | null }[];
  unread_conversations?: number;
  waiting_chats?: { count: number; oldest: WaitingChat[] };
  feedback?: { count: number; average: number | null; low: number; low_orders: { order: number; order_id: number; stars: number; comment: string }[] };
  definitions: { sales: string; orders: string; compared_with: string; feedback?: string };
}

/** One order on the live order board (task 2.6). The board shows a short name and only the suburb (D-153). */
export interface BoardCard {
  id: number;
  number: number;
  status: string;
  status_label: string;
  customer: string;
  fulfilment: "pickup" | "delivery";
  suburb: string;
  due_at: string | null;
  time_text: string;
  late: boolean;
  lines: { name: string; amount: string; unit: string; note: string; weighed: boolean }[];
  notes: string;
  is_paid: boolean;
  total: string;
  next: { to?: string; label?: string; note?: string };
  confirmed_at: string | null;
}

export interface Board {
  now: string;
  today: string;
  tomorrow: boolean;
  count: number;
  late: number;
  columns: { key: string; label: string; orders: BoardCard[] }[];
}

/** The website editor (task 2.9). */
export interface WebsiteVersion { number: number; published_at: string; published_by: string; note: string }

export interface WebsiteState {
  content: Record<string, string | boolean>;
  saved_at: string;
  saved_by: string;
  live: WebsiteVersion | null;
  unpublished_changes: boolean;
  fields: { key: string; label: string; limit: number; long: boolean; help: string }[];
  switches: { key: string; label: string }[];
  can_edit: boolean;
  can_publish: boolean;
}

export const STATUS_LABELS: Record<string, string> = {
  draft: "Draft",
  awaiting_confirmation: "Awaiting customer confirmation",
  confirmed: "Confirmed",
  preparing: "Being prepared",
  final_price_sent: "Final price sent",
  final_price_accepted: "Final price accepted",
  ready: "Ready",
  out_for_delivery: "Out for delivery",
  completed: "Completed",
  cancelled_by_customer: "Cancelled by customer",
  cancelled_by_shop: "Cancelled by shop",
  expired: "Expired",
};

/** A status in words for one order ("Ready for pickup" or "Ready for delivery"). */
export function statusLabel(status: string, fulfilment: string): string {
  if (status === "ready") return fulfilment === "delivery" ? "Ready for delivery" : "Ready for pickup";
  return STATUS_LABELS[status] ?? status;
}

/** An event or catering enquiry (task 3.1). */
export interface EnquiryRow {
  id: number;
  name: string;
  status: "new" | "contacted" | "quoted" | "won" | "lost";
  status_label: string;
  source: "website" | "whatsapp" | "staff";
  source_label: string;
  event_type: string;
  event_type_label: string;
  event_date: string | null;
  start_time: string | null;
  guests: number | null;
  budget: string | null;
  customer: number | null;
  conversation: number | null;
  created_at: string;
  updated_at: string;
}

export interface EnquiryActivity {
  id: number;
  kind: "created" | "status" | "changed" | "note" | "quote";
  kind_label: string;
  text: string;
  by_email: string;
  created_at: string;
}

export interface Enquiry extends EnquiryRow {
  contact_name: string;
  contact_phone: string;
  contact_email: string;
  end_time: string | null;
  venue: string;
  menu: string;
  dietary_needs: string;
  message: string;
  lost_reason: string;
  status_changed_at: string;
  activities: EnquiryActivity[];
  missing: string[];
  quotes: QuoteRow[];
}

export interface Choice {
  value: string;
  label: string;
}

export interface EnquiryPage extends Page<EnquiryRow> {
  counts: Record<string, number>;
  statuses: Choice[];
  event_types: Choice[];
}

/** Per-guest packages and quotes (task 3.2). */
export interface Package {
  id: number;
  name: string;
  description: string;
  items: string;
  price_per_guest: string;
  min_guests: number;
  is_active: boolean;
  sort_order: number;
  updated_at: string;
}

export interface QuoteRow {
  id: number;
  label: string;
  number: number;
  version: number;
  revision: number;
  status: "draft" | "sent" | "replaced" | "cancelled" | "accepted";
  status_label: string;
  expired: boolean;
  total: string;
  valid_until: string;
  sent_at: string | null;
  sent_by_email: string;
  created_at: string;
  updated_at: string;
  /** The customer's private link on the business's address; null for drafts, replaced and cancelled versions (task 3.3). */
  public_url: string | null;
  accepted_at: string | null;
  accepted_name: string;
}

export interface QuoteLine {
  id?: number;
  kind: "package" | "extra";
  package: number | null;
  name: string;
  description: string;
  quantity: string;
  unit: "guest" | "hour" | "each";
  unit_label?: string;
  unit_price: string;
  line_total?: string;
}

export interface Quote extends QuoteRow {
  enquiry: number;
  enquiry_name: string;
  event_date: string | null;
  revision: number;
  guests: number | null;
  notes: string;
  terms: string;
  discount_kind: "" | "amount" | "percent";
  discount_value: string;
  discount_reason: string;
  subtotal: string;
  discount_amount: string;
  gst: string;
  cancel_reason: string;
  lines: QuoteLine[];
  warnings: string[];
  has_draft: number | null;
}

/** FarmConnect (task F.1). */
export type StudentStatus = "pending_email" | "pending_documents" | "under_review" | "approved" | "rejected" | "suspended" | "expired" | "closed";

export interface StudentDocument {
  id: string;
  kind: string;
  kind_label: string;
  status: "under_review" | "approved" | "rejected" | "expired" | "replaced";
  status_label: string;
  original_name: string;
  content_type: string;
  size: number;
  uploaded_at: string;
  expires_on: string | null;
  reason: string;
  reviewed_at: string | null;
  has_file: boolean;
  reviewed_by_email?: string;
}

export interface StudentProfile {
  id: string;
  status: StudentStatus;
  status_label: string;
  status_reason: string;
  public_username: string | null;
  student_code: string | null;
  email: string;
  first_name: string;
  middle_name: string;
  last_name: string;
  nz_mobile: string;
  whatsapp: string;
  telegram: string;
  college: number | null;
  college_name: string;
  course: string;
  study_ends: string | null;
  email_verified_at: string | null;
  verified_at: string | null;
  created_at: string;
  documents: StudentDocument[];
  verified_by_email?: string;
  declared_nepali_student?: boolean;
}

export interface StudentRow {
  id: string;
  status: StudentStatus;
  status_label: string;
  public_username: string | null;
  student_code: string | null;
  name: string;
  college_name: string;
  created_at: string;
  waiting: number;
}

export interface StudentPage extends Page<StudentRow> {
  counts: Record<string, number>;
  statuses: Choice[];
}

export interface College {
  id: number;
  name: string;
  city: string;
}

/** FarmConnect availability and hours (task F.2). */
export interface Region {
  id: number;
  name: string;
}

export interface AvailabilityPreferences {
  preferred_region: number | null;
  preferred_region_name: string;
  desired_weekly_hours: string | null;
  available_from: string | null;
}

export interface AvailabilitySlot {
  id: string;
  weekday: number;
  weekday_name: string;
  start_time: string;
  end_time: string;
  hours: string;
  effective_from: string | null;
  effective_until: string | null;
}

export type ExceptionKind = "unavailable" | "available";
export type ExceptionReason = "exam" | "holiday" | "timetable" | "personal" | "other";

export interface AvailabilityException {
  id: string;
  start_date: string;
  end_date: string;
  kind: ExceptionKind;
  start_time: string | null;
  end_time: string | null;
  reason: ExceptionReason;
  reason_label: string;
  note: string;
}

export interface MyAvailability {
  slots: AvailabilitySlot[];
  exceptions: AvailabilityException[];
  weekly_hours: string;
}

export interface StaffAvailability extends MyAvailability {
  preferences: AvailabilityPreferences;
}

export interface HoursRecord {
  id: string;
  date: string;
  scheduled_hours: string | null;
  actual_hours: string | null;
  note: string;
  flagged: boolean;
  flag_note: string;
  flagged_at: string | null;
  created_by_name: string;
  updated_at: string;
  /** Task F.3: the farm job this entry is for, if staff picked one. */
  job?: string | null;
  job_title?: string;
}

export interface HoursWeek {
  week_start: string;
  scheduled: string;
  actual: string;
}

export interface HoursList {
  records: HoursRecord[];
  weeks: HoursWeek[];
}

/* ---- Farms, jobs and applications (task F.3) ---- */

export type FarmCategory = "kiwifruit" | "avocado" | "orchard" | "berries" | "vegetables" | "dairy" | "packhouse" | "other";
export type FarmStatus = "draft" | "published" | "archived";
export type WorkType = "picking" | "packing" | "pruning" | "thinning" | "planting" | "harvesting" | "general";
export type JobStatus = "draft" | "published" | "closed";
export type ApplicationStatus = "applied" | "under_review" | "shortlisted" | "accepted" | "rejected" | "withdrawn" | "completed";

export interface MyApplicationRef {
  id: string;
  status: ApplicationStatus;
  status_label: string;
}

export interface JobCard {
  id: string;
  title: string;
  farm_name: string;
  region: number;
  region_name: string;
  work_type: WorkType;
  work_type_label: string;
  location: string;
  start_date: string;
  end_date: string;
  application_deadline: string | null;
  pay_text: string;
  workers_required: number;
  verified_only: boolean;
  my_application: MyApplicationRef | null;
}

export interface JobSearchPage {
  count: number;
  page: number;
  pages: number;
  results: JobCard[];
}

export interface JobFarmInfo {
  id: string;
  name: string;
  category_label: string;
  region_name: string;
  website: string;
  about: string;
  transport_notes: string;
  accommodation_notes: string;
}

export interface JobDetail extends JobCard {
  description: string;
  working_days: string;
  working_hours: string;
  requirements: string;
  transport_text: string;
  accommodation_text: string;
  version: number;
  farm: JobFarmInfo;
  can_apply: boolean;
  why_not: string;
}

export interface Application {
  id: string;
  job: string;
  job_title: string;
  farm_name: string;
  start_date: string;
  end_date: string;
  status: ApplicationStatus;
  status_label: string;
  reason: string;
  applied_at: string;
  updated_at: string;
  can_withdraw: boolean;
}

export interface ApplicationEvent {
  from_status: string;
  to_status: string;
  actor_name: string;
  note: string;
  at: string;
}

export interface StaffApplication extends Application {
  student: { id: string; public_username: string | null; student_code: string | null; name: string; status: StudentStatus; status_label: string };
  student_was_verified: boolean;
  cover_note: string;
  job_version: number;
  decided_by_name: string;
  decided_at: string | null;
  events?: ApplicationEvent[];
  warning?: string;
}

export interface Farm {
  id: string;
  name: string;
  business_name: string;
  nzbn: string;
  category: FarmCategory;
  category_label: string;
  region: number;
  region_name: string;
  address: string;
  website: string;
  contact_person: string;
  contact_phone: string;
  contact_email: string;
  transport_notes: string;
  accommodation_notes: string;
  about: string;
  status: FarmStatus;
  job_count: number;
  open_job_count: number;
  created_at: string;
  updated_at: string;
}

export interface StaffJob {
  id: string;
  farm: string;
  farm_name: string;
  region_name: string;
  title: string;
  description: string;
  work_type: WorkType;
  location: string;
  workers_required: number;
  pay_text: string;
  start_date: string;
  end_date: string;
  working_days: string;
  working_hours: string;
  requirements: string;
  transport_text: string;
  accommodation_text: string;
  application_deadline: string | null;
  verified_only: boolean;
  status: JobStatus;
  version: number;
  published_at: string | null;
  closed_at: string | null;
  is_open: boolean;
  ended: boolean;
  application_counts: Partial<Record<ApplicationStatus, number>>;
  accepted_count: number;
  created_at?: string;
  updated_at?: string;
}

/* ---- Drivers and vehicles (FarmConnect task F.4) ---- */

export type DriverStatus = "draft" | "under_review" | "approved" | "rejected" | "suspended" | "expired";
export type VehicleStatus = "under_review" | "approved" | "rejected" | "expired" | "retired";

export interface DriverLicenceDocument {
  id: string;
  status: StudentDocument["status"];
  uploaded_at: string;
  reason: string;
  expires_on: string | null;
}

export interface VehicleMe {
  id: string;
  make: string;
  model: string;
  year: number;
  colour: string;
  registration: string;
  passenger_seats: number;
  rego_expires: string;
  wof_expires: string;
  insured: boolean;
  status: VehicleStatus;
  status_label: string;
  reason: string;
  current: boolean;
}

export interface DriverMe {
  id: string;
  status: DriverStatus;
  status_label: string;
  full_licence_confirmed: boolean;
  licence_number: string;
  licence_expires: string | null;
  reason: string;
  licence_document: DriverLicenceDocument | null;
  can_publish_trips: boolean;
  why_not: string[];
  vehicles: VehicleMe[];
}

export type StaffVehicle = Omit<VehicleMe, "registration"> & { registration_hint: string };

export interface StaffDriverRow {
  id: string;
  student: { id: string; public_username: string | null; student_code: string | null; name: string };
  status: DriverStatus;
  status_label: string;
  licence_number_hint: string;
  licence_expires: string | null;
  vehicles_to_check: number;
  updated_at: string;
}

export interface StaffDriver extends StaffDriverRow {
  reason: string;
  reviewer_name: string;
  reviewed_at: string | null;
  full_licence_confirmed: boolean;
  licence_document: DriverLicenceDocument | null;
  can_publish_trips: boolean;
  why_not: string[];
  vehicles: StaffVehicle[];
}

export interface DriverNumbers {
  licence_number: string;
  vehicles: { id: string; registration: string }[];
}

/** FarmConnect carpool trips and seat bookings (task F.5). Times are ISO strings; show them in New Zealand time. */
export type TripStatus = "published" | "cancelled" | "completed";
export type BookingStatus = "pending" | "accepted" | "rejected" | "cancelled" | "completed" | "no_show";
export type PaymentStatus = "not_needed" | "not_paid" | "paid";
export type PaymentMethod = "" | "cash" | "bank_transfer" | "other";
export type CancelledBy = "" | "passenger" | "driver" | "staff" | "system";

export interface TripCard {
  id: string;
  origin: number;
  origin_name: string;
  destination: number;
  destination_name: string;
  departs_at: string;
  returns_at: string | null;
  pickup: string;
  dropoff: string;
  seats_offered: number;
  seats_left: number;
  share_per_seat: string | null;
  free: boolean;
  driver: { public_username: string | null; first_name: string };
  car: { make: string; model: string; colour: string };
  job: { id: string; title: string } | null;
  notes: string;
  my_booking: { id: string; status: BookingStatus; status_label: string; seats: number } | null;
  is_mine: boolean;
}

export interface TripSearchPage {
  count: number;
  page: number;
  pages: number;
  results: TripCard[];
}

export interface TripLite {
  id: string;
  origin_name: string;
  destination_name: string;
  departs_at: string;
  returns_at: string | null;
  pickup: string;
  dropoff: string;
  status: TripStatus;
}

export interface Booking {
  id: string;
  trip: TripLite;
  seats: number;
  status: BookingStatus;
  status_label: string;
  note: string;
  total: string | null;
  share_per_seat: string | null;
  payment_status: PaymentStatus;
  payment_method: PaymentMethod;
  late_cancel: boolean;
  cancel_reason: string;
  cancelled_by: CancelledBy;
  reject_reason: string;
  contact: string | null;
  driver: { public_username: string | null; first_name: string };
  requested_at: string;
}

export interface DriverBooking {
  id: string;
  passenger: { public_username: string | null; first_name: string };
  seats: number;
  status: BookingStatus;
  status_label: string;
  note: string;
  total: string | null;
  payment_status: PaymentStatus;
  payment_method: PaymentMethod;
  late_cancel: boolean;
  cancel_reason: string;
  cancelled_by: CancelledBy;
  contact: string | null;
  requested_at: string;
}

export interface DriverTrip extends TripCard {
  vehicle: string;
  status: TripStatus;
  cancel_reason: string;
  bookings: DriverBooking[];
}

/** Staff see trips with their bookings but never phone numbers. */
export interface StaffTrip extends Omit<TripCard, "my_booking" | "is_mine"> {
  status: TripStatus;
  status_label?: string;
  cancel_reason: string;
  bookings?: DriverBooking[];
  accepted_seats?: number;
}

/* FarmConnect dashboards (task F.8a): counts and sums only, never names or numbers that identify a person. */
export type Counts<K extends string> = Partial<Record<K, number>>;

export interface StaffDashboard {
  as_of: string;
  weeks: string[];
  students: {
    by_status: Counts<StudentStatus>;
    joined_per_week: number[];
    verified_per_week: number[];
    ids_waiting: number;
    ids_expiring_30_days: number;
  };
  drivers: {
    by_status: Counts<DriverStatus>;
    cars_by_status: Counts<VehicleStatus>;
    licences_expiring_30_days: number;
    cars_rego_or_wof_expiring_30_days: number;
    can_offer_rides: number;
  };
  jobs: { open: number; applications_by_status: Counts<ApplicationStatus>; applications_per_week: number[] };
  rides: {
    trips_per_week: { published: number[]; completed: number[]; cancelled: number[] };
    seats_offered_per_week: number[];
    seats_booked_per_week: number[];
    fill_rate_percent: number | null;
    bookings_by_status: Counts<BookingStatus>;
    no_shows: number;
    late_cancels: number;
    top_routes: { from: string; to: string; trips: number }[];
    payments: Counts<PaymentStatus>;
  };
  hours: { scheduled_per_week: string[]; actual_per_week: string[] };
}

export interface MyDashboard {
  as_of: string;
  weeks: string[];
  student: {
    status: StudentStatus;
    desired_weekly_hours: string | null;
    available_hours_per_week: string;
    hours: { scheduled_per_week: string[]; actual_per_week: string[] };
    applications_by_status: Counts<ApplicationStatus>;
    rides: { upcoming: number; completed: number; no_shows: number; late_cancels: number; waiting: number };
  };
  driver: null | {
    status: DriverStatus;
    can_publish_trips: boolean;
    trips: { upcoming: number; completed: number; cancelled: number };
    trips_per_week: number[];
    seats_offered_total: number;
    seats_filled_total: number;
    passengers_carried: number;
    fill_rate_percent: number | null;
    payments: { paid: number; not_paid: number };
    shares_paid_total: string;
    next_expiry: { what: "licence" | "rego" | "wof"; date: string; days: number } | null;
  };
}
