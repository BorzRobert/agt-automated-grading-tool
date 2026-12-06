import React, { useState } from "react";
import { Link, NavLink } from "react-router-dom";
import { useResults } from "../results/ResultsContext";

interface AppLayoutProps {
  children: React.ReactNode;
}

export const AppLayout: React.FC<AppLayoutProps> = ({ children }) => {
  const { results } = useResults();
  const [menuOpen, setMenuOpen] = useState(false);
  return (
    <div className="app-shell">
      <header className="topbar">
        <Link to="/" className="brand-link" aria-label="Go to the main page">
          <div className="brand-wrap">
            <span className="brand-mark">AGT</span>
            <span className="brand-text">Automated Grading Tool</span>
          </div>
        </Link>

        <button
          type="button"
          className="nav-toggle"
          aria-expanded={menuOpen}
          aria-controls="main-nav"
          onClick={() => setMenuOpen((open) => !open)}
        >
          <span className="nav-toggle-icon" aria-hidden="true">
            {menuOpen ? "✕" : "☰"}
          </span>
          Menu
        </button>

        <nav
          id="main-nav"
          className={menuOpen ? "main-nav open" : "main-nav"}
          aria-label="Main navigation"
          onClick={() => setMenuOpen(false)}
        >
          <NavLink to="/" end className={({ isActive }) => (isActive ? "nav-link active" : "nav-link")}>
            Upload Form
          </NavLink>
          <NavLink to="/template" className={({ isActive }) => (isActive ? "nav-link active" : "nav-link")}>
            Blank Template
          </NavLink>
          {results && (
            <NavLink to="/results" className={({ isActive }) => (isActive ? "nav-link active" : "nav-link")}>
              Results
            </NavLink>
          )}
          <NavLink to="/guide" className={({ isActive }) => (isActive ? "nav-link active" : "nav-link")}>
            How to Use
          </NavLink>
        </nav>
      </header>

      <div className="page-scroll">
        <main className="page-shell">{children}</main>
      </div>
    </div>
  );
};
