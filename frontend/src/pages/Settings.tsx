import React, { useState } from 'react';
import { Sidebar } from '../components/Sidebar';
import { Settings as SettingsIcon, Shield, User, Bell } from 'lucide-react';
import { useAuth } from '../context/AuthContext';

function getEmailFromToken(token: string | null) {
  if (!token) return 'Unknown';
  try {
    const payload = token.split('.')[1];
    const decoded = atob(payload.replace(/-/g, '+').replace(/_/g, '/'));
    return JSON.parse(decoded).sub || 'Unknown';
  } catch (e) {
    return 'Unknown';
  }
}

export const Settings: React.FC = () => {
  const { token } = useAuth();
  const email = getEmailFromToken(token);

  const [isEditingPassword, setIsEditingPassword] = useState(false);
  const [oldPassword, setOldPassword] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [message, setMessage] = useState({ text: '', type: '' });

  const handleChangePassword = async (e: React.FormEvent) => {
    e.preventDefault();
    if (newPassword !== confirmPassword) {
      setMessage({ text: 'New passwords do not match', type: 'error' });
      return;
    }
    try {
      const res = await fetch('/api/v1/auth/password', {
        method: 'POST',
        headers: { 
          'Content-Type': 'application/json',
          'Authorization': `Bearer ${token}` 
        },
        body: JSON.stringify({ old_password: oldPassword, new_password: newPassword })
      });
      const data = await res.json();
      if (!res.ok) {
        setMessage({ text: data.detail || 'Failed to change password', type: 'error' });
      } else {
        setMessage({ text: 'Password changed successfully', type: 'success' });
        setOldPassword('');
        setNewPassword('');
        setConfirmPassword('');
        setIsEditingPassword(false);
      }
    } catch (e: any) {
      setMessage({ text: e.message, type: 'error' });
    }
  };

  return (
    <div className="app-container">
      <Sidebar />
      <main className="main-content">
        <div className="mb-8">
          <h1 className="text-3xl font-bold flex items-center gap-3">
            <SettingsIcon size={32} className="text-accent" />
            Settings
          </h1>
          <p className="text-secondary mt-2">Manage your account preferences and configurations.</p>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
          <div className="glass-card">
            <h2 className="text-xl font-bold mb-4 flex items-center gap-2">
              <User className="text-accent" size={24} />
              Profile Information
            </h2>
            <div className="space-y-4">
              <div>
                <label className="block text-sm font-medium text-secondary mb-1">Email Address</label>
                <input 
                  type="email" 
                  disabled
                  value={email} 
                  className="w-full p-3 rounded bg-black/20 border border-white/10 text-white cursor-not-allowed opacity-70"
                />
              </div>
              <p className="text-sm text-secondary">To change your email, please contact support.</p>
            </div>
          </div>

          <div className="glass-card">
            <h2 className="text-xl font-bold mb-4 flex items-center gap-2">
              <Shield className="text-accent" size={24} />
              Security
            </h2>
            <div className="space-y-4">
              <div>
                {!isEditingPassword ? (
                  <button onClick={() => setIsEditingPassword(true)} className="btn-primary w-full">Change Password</button>
                ) : (
                  <form onSubmit={handleChangePassword} className="space-y-3 bg-black/20 p-4 rounded border border-white/5">
                    <input 
                      type="password" 
                      placeholder="Old Password" 
                      className="w-full p-2 rounded bg-black/40 border border-white/10 text-white" 
                      value={oldPassword} onChange={e => setOldPassword(e.target.value)} required 
                    />
                    <input 
                      type="password" 
                      placeholder="New Password" 
                      className="w-full p-2 rounded bg-black/40 border border-white/10 text-white" 
                      value={newPassword} onChange={e => setNewPassword(e.target.value)} required 
                    />
                    <input 
                      type="password" 
                      placeholder="Confirm New Password" 
                      className="w-full p-2 rounded bg-black/40 border border-white/10 text-white" 
                      value={confirmPassword} onChange={e => setConfirmPassword(e.target.value)} required 
                    />
                    <div className="flex gap-2 pt-2">
                      <button type="submit" className="btn-primary flex-1 py-2">Save</button>
                      <button type="button" onClick={() => setIsEditingPassword(false)} className="w-full p-2 rounded border border-white/20 hover:bg-white/5 flex-1">Cancel</button>
                    </div>
                  </form>
                )}
                {message.text && (
                  <p className={`mt-2 text-sm ${message.type === 'error' ? 'text-red-400' : 'text-success'}`}>{message.text}</p>
                )}
              </div>
              <div>
                <button className="w-full p-3 rounded border border-red-500/50 text-red-400 hover:bg-red-500/10 transition-colors">
                  Enable Two-Factor Authentication
                </button>
              </div>
            </div>
          </div>

          <div className="glass-card md:col-span-2">
            <h2 className="text-xl font-bold mb-4 flex items-center gap-2">
              <Bell className="text-accent" size={24} />
              Notifications
            </h2>
            <div className="space-y-4">
              <div className="flex items-center justify-between p-4 bg-black/20 rounded border border-white/5">
                <div>
                  <h3 className="font-medium">Email Summaries</h3>
                  <p className="text-sm text-secondary">Receive a weekly digest of your receipts and spending.</p>
                </div>
                <label className="relative inline-flex items-center cursor-pointer">
                  <input type="checkbox" className="sr-only peer" defaultChecked />
                  <div className="w-11 h-6 bg-gray-700 peer-focus:outline-none rounded-full peer peer-checked:after:translate-x-full peer-checked:after:border-white after:content-[''] after:absolute after:top-[2px] after:left-[2px] after:bg-white after:border-gray-300 after:border after:rounded-full after:h-5 after:w-5 after:transition-all peer-checked:bg-accent"></div>
                </label>
              </div>
            </div>
          </div>
        </div>
      </main>
    </div>
  );
};
