import Sidebar from "./components/Sidebar";
import LogsTable from "./components/LogsTable";

export default function App() {
  return (
    <div className="min-h-screen bg-slate-950">
      <Sidebar />
      <main className="ml-64 min-h-screen bg-slate-950 px-10 py-8">
        <h1 className="text-2xl font-semibold text-white">Dashboard Content</h1>
        <div className="mt-6">
          <LogsTable />
        </div>
      </main>
    </div>
  );
}