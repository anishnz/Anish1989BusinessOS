/** Menu items and the permission each one needs. Items the person cannot use are not shown. */
export interface NavItem {
  to: string;
  label: string;
  needs: string;
}

export const NAV: NavItem[] = [
  { to: "/", label: "Dashboard", needs: "reports.view" },
  { to: "/orders", label: "Orders", needs: "orders.view" },
  { to: "/board", label: "Board", needs: "orders.view" },
  { to: "/inbox", label: "Inbox", needs: "crm.view" },
  { to: "/products", label: "Products", needs: "products.view" },
  { to: "/enquiries", label: "Enquiries", needs: "events.view" },
  { to: "/packages", label: "Packages", needs: "events.view" },
  { to: "/customers", label: "Customers", needs: "crm.view" },
  { to: "/website", label: "Website", needs: "websites.view" },
  { to: "/farmconnect", label: "FarmConnect dashboard", needs: "farmconnect.view" },
  { to: "/students", label: "Students", needs: "farmconnect.view" },
  { to: "/farms", label: "Farms", needs: "farmconnect.view" },
  { to: "/farm-jobs", label: "Farm jobs", needs: "farmconnect.view" },
  { to: "/drivers", label: "Drivers", needs: "farmconnect.view" },
  { to: "/trips", label: "Trips", needs: "farmconnect.view" },
  { to: "/student", label: "My account", needs: "farmconnect.student" },
  { to: "/student/dashboard", label: "My dashboard", needs: "farmconnect.student" },
  { to: "/student/availability", label: "My availability", needs: "farmconnect.student" },
  { to: "/student/hours", label: "My hours", needs: "farmconnect.student" },
  { to: "/jobs", label: "Farm jobs", needs: "farmconnect.student" },
  { to: "/student/applications", label: "My applications", needs: "farmconnect.student" },
  { to: "/student/driving", label: "Driving", needs: "farmconnect.student" },
  { to: "/rides", label: "Rides", needs: "farmconnect.student" },
  { to: "/student/bookings", label: "My rides", needs: "farmconnect.student" },
  { to: "/student/trips", label: "My trips", needs: "farmconnect.driver" },
];

export function visibleNav(usable: string[]): NavItem[] {
  const allowed = new Set(usable);
  return NAV.filter((item) => allowed.has(item.needs));
}

/** Where to go after login: the first page the person can use. */
export function homePath(usable: string[]): string {
  return visibleNav(usable)[0]?.to ?? "/nothing";
}
