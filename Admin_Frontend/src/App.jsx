import React from 'react';
import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom';
import TestPage from './pages/TestPage';

function App() {
  return (
    <BrowserRouter>
      <Routes>
        {/* Force the server to launch directly into the Test Page */}
        <Route path="/" element={<Navigate to="/test" />} />
        
        {/* The dedicated Testing Route */}
        <Route path="/test" element={<TestPage />} />
      </Routes>
    </BrowserRouter>
  );
}

export default App;