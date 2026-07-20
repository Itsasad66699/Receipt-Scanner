import React from 'react';
import { NavLink } from 'react-router-dom';
import { LayoutDashboard, FileText, Settings, LogOut, Receipt } from 'lucide-react';
import { useAuth } from '../context/AuthContext';

export const Sidebar: React.FC = () => {
  const { logout } = useAuth();

  return (
    <aside className="sidebar">
      <div className="flex items-center gap-2 mb-10 text-accent">
        <Receipt size={32} />
        <h1 className="text-xl font-bold text-gradient">Receipt Intel</h1>
      </div>

      <nav className="flex" style={{ flexDirection: 'column', flex: 1 }}>
        <NavLink 
          to="/" 
          className={({ isActive }) => `nav-link ${isActive ? 'active' : ''}`}
        >
          <LayoutDashboard size={20} />
          Dashboard
        </NavLink>
        <NavLink 
          to="/receipts" 
          className={({ isActive }) => `nav-link ${isActive ? 'active' : ''}`}
        >
          <FileText size={20} />
          Receipts
        </NavLink>
        <NavLink 
          to="/settings" 
          className={({ isActive }) => `nav-link ${isActive ? 'active' : ''}`}
        >
          <Settings size={20} />
          Settings
        </NavLink>

        <div style={{ marginTop: 'auto' }}>
          <button 
            onClick={logout}
            className="nav-link w-full text-left"
            style={{ border: 'none', background: 'transparent', cursor: 'pointer' }}
          >
            <LogOut size={20} />
            Sign Out
          </button>
        </div>
      </nav>
    </aside>
  );
};
