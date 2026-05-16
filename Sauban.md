# Sauban Ahmad - Project Documentation

## Role & Responsibilities
- Frontend Development
- UI/UX Architecture
- Final Executable Compilation 

## Tools Used
- Cursor IDE
- React & Vite
- Node.js

## Progress Tracker
### Pre-Project Setup
- [x] Installed Cursor and authenticated student account.
- [x] Cloned repository and established `Sauban_frontend` branch.
- [x] Booted local Vite development server.

### Phase 1: Core UI Architecture & Navigation
- [x] **Sidebar Refactoring:** Converted static sidebar into a professional, collapsible off-canvas drawer using Tailwind transitions and implemented active-state routing.
- [x] **Header Enhancements:** Migrated "OmniGuard" branding to the top bar (acting as a home route) and implemented a functional Light/Dark theme toggle modifying the root HTML class.
- [x] **React Router Integration:** Set up `react-router-dom` to handle multi-page navigation between the Dashboard, Employee Screen, and Notifications.
- [x] **Contextual Search:** Built a conditional global search bar that dynamically mounts only when viewing the Employee screen using `useLocation`.

### Phase 2: Dashboard & Data Visualization
- [x] **Dashboard Layout Optimization:** Cleaned up monolithic layouts, removed redundant headers, and built a sleek 4-column metric stat row.
- [x] **Interactive Data Rows:** Wired monitored system rows with `useNavigate` to programmatically route the admin to a specific employee's detail view upon click.
- [x] **Global Alerts Modal:** Implemented a full-screen overlay modal triggered by the "Flagged Processes" stat card to view fleet-wide security alerts.

### Phase 3: Employee Screen & Component Modularization
- [x] **Component Migration:** Successfully extracted and localized Cheema's monolithic snapshot and process components into the dedicated Employee Screen.
- [x] **Terminal UI Construction:** Built a custom, dark-themed simulated Command Terminal interface for remote shell interactions.
- [x] **Modular Modals:** Added localized full-screen maximize functionality for the Process Table, Terminal, and Live Logs containers.

### Phase 4: System Feedback & Theming
- [x] **Dynamic Notification System:** Lifted notification state to the parent app, creating a dynamic unread badge counter on the header bell icon.
- [x] **Custom Toast Engine:** Engineered a non-blocking, slide-in Toast notification system to handle asynchronous simulated actions (e.g., Report Generation) and live incoming alerts.
- [x] **Global Theme Audit:** Performed a comprehensive codebase sweep to fix Tailwind contrast bugs, ensuring 100% text readability and surface consistency across both Light and Dark modes.