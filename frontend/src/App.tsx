import { Navigate, Route, Routes, useLocation } from "react-router-dom";

import { isReady, useAuth } from "./auth";
import Layout from "./components/Layout";
import { homePath } from "./nav";
import Board from "./pages/Board";
import Customers from "./pages/Customers";
import DriverDetail from "./pages/DriverDetail";
import Drivers from "./pages/Drivers";
import DashboardPage from "./pages/Dashboard";
import Enquiries from "./pages/Enquiries";
import EnquiryDetail from "./pages/EnquiryDetail";
import FarmDashboard from "./pages/FarmDashboard";
import FarmDetail from "./pages/FarmDetail";
import FarmJobDetail from "./pages/FarmJobDetail";
import FarmJobs from "./pages/FarmJobs";
import Farms from "./pages/Farms";
import JobDetail from "./pages/JobDetail";
import Jobs from "./pages/Jobs";
import Join from "./pages/Join";
import MyApplications from "./pages/MyApplications";
import MyDashboard from "./pages/MyDashboard";
import Packages from "./pages/Packages";
import StudentAvailability from "./pages/StudentAvailability";
import StudentDetail from "./pages/StudentDetail";
import StudentDriving from "./pages/StudentDriving";
import Rides from "./pages/Rides";
import RideDetail from "./pages/RideDetail";
import MyRides from "./pages/MyRides";
import MyTrips from "./pages/MyTrips";
import MyTripDetail from "./pages/MyTripDetail";
import Trips from "./pages/Trips";
import TripDetail from "./pages/TripDetail";
import StudentHome from "./pages/StudentHome";
import StudentHours from "./pages/StudentHours";
import Students from "./pages/Students";
import VerifyEmail from "./pages/VerifyEmail";
import QuoteEditor from "./pages/QuoteEditor";
import Inbox from "./pages/Inbox";
import Login from "./pages/Login";
import MfaVerify from "./pages/MfaVerify";
import NewOrder from "./pages/NewOrder";
import Nothing from "./pages/Nothing";
import OrderDetail from "./pages/OrderDetail";
import Orders from "./pages/Orders";
import Products from "./pages/Products";
import Thread from "./pages/Thread";
import Website from "./pages/Website";

function Guard({ needs, children }: { needs?: string; children: React.ReactElement }) {
  const { loading, state, perms, can } = useAuth();
  const location = useLocation();
  if (loading) return <p className="center muted">Loading…</p>;
  if (!state) return <Navigate to="/login" replace state={{ from: location.pathname }} />;
  if (state.mfa.setup_required) {
    window.location.assign(`/account/mfa/setup/?next=${encodeURIComponent("/app" + location.pathname)}`);
    return null;
  }
  if (!isReady(state)) return <Navigate to="/mfa" replace state={{ from: location.pathname }} />;
  if (!perms) return <p className="center muted">Loading…</p>;
  if (needs && !can(needs)) return <Navigate to={homePath(perms.usable)} replace />;
  return children;
}

export default function App() {
  const { perms } = useAuth();
  return (
    <Routes>
      <Route path="/login" element={<Login />} />
      <Route path="/mfa" element={<MfaVerify />} />
      <Route path="/join" element={<Join />} />
      <Route path="/verify-email" element={<VerifyEmail />} />
      <Route element={<Guard><Layout /></Guard>}>
        <Route index element={perms && !perms.usable.includes("reports.view") ? <Navigate to={homePath(perms.usable)} replace /> : <Guard needs="reports.view"><DashboardPage /></Guard>} />
        <Route path="orders" element={<Guard needs="orders.view"><Orders /></Guard>} />
        <Route path="orders/new" element={<Guard needs="orders.create"><NewOrder /></Guard>} />
        <Route path="orders/:id" element={<Guard needs="orders.view"><OrderDetail /></Guard>} />
        <Route path="board" element={<Guard needs="orders.view"><Board /></Guard>} />
        <Route path="inbox" element={<Guard needs="crm.view"><Inbox /></Guard>} />
        <Route path="inbox/:id" element={<Guard needs="crm.view"><Thread /></Guard>} />
        <Route path="products" element={<Guard needs="products.view"><Products /></Guard>} />
        <Route path="enquiries" element={<Guard needs="events.view"><Enquiries /></Guard>} />
        <Route path="enquiries/:id" element={<Guard needs="events.view"><EnquiryDetail /></Guard>} />
        <Route path="packages" element={<Guard needs="events.view"><Packages /></Guard>} />
        <Route path="quotes/:id" element={<Guard needs="events.view"><QuoteEditor /></Guard>} />
        <Route path="customers" element={<Guard needs="crm.view"><Customers /></Guard>} />
        <Route path="website" element={<Guard needs="websites.view"><Website /></Guard>} />
        <Route path="farmconnect" element={<Guard needs="farmconnect.view"><FarmDashboard /></Guard>} />
        <Route path="students" element={<Guard needs="farmconnect.view"><Students /></Guard>} />
        <Route path="students/:id" element={<Guard needs="farmconnect.view"><StudentDetail /></Guard>} />
        <Route path="student" element={<Guard needs="farmconnect.student"><StudentHome /></Guard>} />
        <Route path="student/dashboard" element={<Guard needs="farmconnect.student"><MyDashboard /></Guard>} />
        <Route path="student/availability" element={<Guard needs="farmconnect.student"><StudentAvailability /></Guard>} />
        <Route path="student/hours" element={<Guard needs="farmconnect.student"><StudentHours /></Guard>} />
        <Route path="student/applications" element={<Guard needs="farmconnect.student"><MyApplications /></Guard>} />
        <Route path="student/driving" element={<Guard needs="farmconnect.student"><StudentDriving /></Guard>} />
        <Route path="drivers" element={<Guard needs="farmconnect.view"><Drivers /></Guard>} />
        <Route path="drivers/:id" element={<Guard needs="farmconnect.view"><DriverDetail /></Guard>} />
        <Route path="trips" element={<Guard needs="farmconnect.view"><Trips /></Guard>} />
        <Route path="trips/:id" element={<Guard needs="farmconnect.view"><TripDetail /></Guard>} />
        <Route path="rides" element={<Guard needs="farmconnect.student"><Rides /></Guard>} />
        <Route path="rides/:id" element={<Guard needs="farmconnect.student"><RideDetail /></Guard>} />
        <Route path="student/bookings" element={<Guard needs="farmconnect.student"><MyRides /></Guard>} />
        <Route path="student/trips" element={<Guard needs="farmconnect.driver"><MyTrips /></Guard>} />
        <Route path="student/trips/:id" element={<Guard needs="farmconnect.driver"><MyTripDetail /></Guard>} />
        <Route path="jobs" element={<Guard needs="farmconnect.student"><Jobs /></Guard>} />
        <Route path="jobs/:id" element={<Guard needs="farmconnect.student"><JobDetail /></Guard>} />
        <Route path="farms" element={<Guard needs="farmconnect.view"><Farms /></Guard>} />
        <Route path="farms/:id" element={<Guard needs="farmconnect.view"><FarmDetail /></Guard>} />
        <Route path="farm-jobs" element={<Guard needs="farmconnect.view"><FarmJobs /></Guard>} />
        <Route path="farm-jobs/:id" element={<Guard needs="farmconnect.view"><FarmJobDetail /></Guard>} />
        <Route path="nothing" element={<Nothing />} />
        <Route path="*" element={<Nothing notFound />} />
      </Route>
    </Routes>
  );
}
