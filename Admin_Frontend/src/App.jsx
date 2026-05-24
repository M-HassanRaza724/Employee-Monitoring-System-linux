import { BrowserRouter as Router, Routes, Route } from "react-router-dom";
import MainLayout from "./layouts/MainLayout";
import Dashboard from "./pages/Dashboard";
import EmployeeScreen from "./pages/EmployeeScreen";
import EmployeesPage from "./pages/EmployeesPage";
import NotificationsPage from "./pages/NotificationsPage";
import ProcessPoliciesPage from "./pages/ProcessPoliciesPage";
import ReportPage from "./pages/ReportPage";
import IndividualReportPage from "./pages/IndividualReportPage";

export default function App() {
  return (
    <Router>
      <Routes>
        <Route element={<MainLayout />}>
          <Route path="/" element={<Dashboard />} />
          <Route path="/employees" element={<EmployeesPage />} />
          <Route path="/employee-details" element={<EmployeeScreen />} />
          <Route path="/notifications" element={<NotificationsPage />} />
          <Route path="/policies" element={<ProcessPoliciesPage />} />
        </Route>
        {/* Report page exists outside of MainLayout so it hides sidebar/header for printing */}
        <Route path="/report" element={<ReportPage />} />
        <Route path="/agent-report/:id" element={<IndividualReportPage />} />
      </Routes>
    </Router>
  );
}