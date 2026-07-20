import React, { useEffect, useState } from 'react';
import { useAuth } from '../context/AuthContext';
import { Sidebar } from '../components/Sidebar';
import { BarChart, Bar, XAxis, YAxis, Tooltip, ResponsiveContainer, PieChart, Pie, Cell } from 'recharts';
import { DollarSign, FileText, TrendingUp } from 'lucide-react';

export const Dashboard: React.FC = () => {
  const { token } = useAuth();
  const [summary, setSummary] = useState<any>(null);
  const [byMonth, setByMonth] = useState<any[]>([]);
  const [byStore, setByStore] = useState<any[]>([]);
  const [topItems, setTopItems] = useState<any[]>([]); // eslint-disable-line @typescript-eslint/no-unused-vars
  const [loading, setLoading] = useState(true);

  const COLORS = ['#8b5cf6', '#a78bfa', '#c4b5fd', '#ec4899', '#f472b6'];

  useEffect(() => {
    const fetchAnalytics = async () => {
      try {
        const headers = { 'Authorization': `Bearer ${token}` };
        
        const [sumRes, monthRes, storeRes, itemsRes] = await Promise.all([
          fetch('/api/v1/analytics/summary', { headers }),
          fetch('/api/v1/analytics/by-month', { headers }),
          fetch('/api/v1/analytics/by-store', { headers }),
          fetch('/api/v1/analytics/top-items?limit=5', { headers })
        ]);

        setSummary(await sumRes.json());
        setByMonth(await monthRes.json());
        setByStore(await storeRes.json());
        setTopItems(await itemsRes.json());
      } catch (err) {
        console.error("Failed to load analytics", err);
      } finally {
        setLoading(false);
      }
    };
    fetchAnalytics();
  }, [token]);

  const handleDownloadCsv = async () => {
    try {
      const res = await fetch('/api/v1/export/csv', {
        headers: { 'Authorization': `Bearer ${token}` }
      });
      if (!res.ok) throw new Error('Failed to download CSV');
      
      const blob = await res.blob();
      const url = window.URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = 'receipts_export.csv';
      document.body.appendChild(a);
      a.click();
      window.URL.revokeObjectURL(url);
      document.body.removeChild(a);
    } catch (err) {
      console.error(err);
      alert('Failed to download CSV');
    }
  };

  if (loading) return <div className="app-container"><Sidebar /><div className="main-content">Loading...</div></div>;

  return (
    <div className="app-container">
      <Sidebar />
      <main className="main-content">
        <div className="mb-8 flex justify-between items-center">
          <div>
            <h1 className="text-3xl font-bold">Dashboard</h1>
            <p className="text-secondary">Overview of your spending analytics.</p>
          </div>
          <button className="btn-secondary" onClick={handleDownloadCsv}>
            <FileText size={18} />
            Export CSV
          </button>
        </div>

        {/* Summary Cards */}
        <div className="grid grid-cols-3 mb-8">
          <div className="glass-card flex items-center gap-4">
            <div className="p-4 rounded-full" style={{ background: 'rgba(139, 92, 246, 0.2)', color: 'var(--accent)' }}>
              <DollarSign size={24} />
            </div>
            <div>
              <p className="text-sm font-bold text-secondary">Total Spent</p>
              <h2 className="text-2xl mt-2">${summary?.total_spent?.toFixed(2) || '0.00'}</h2>
            </div>
          </div>
          
          <div className="glass-card flex items-center gap-4">
            <div className="p-4 rounded-full" style={{ background: 'rgba(16, 185, 129, 0.2)', color: 'var(--success)' }}>
              <FileText size={24} />
            </div>
            <div>
              <p className="text-sm font-bold text-secondary">Receipts Scanned</p>
              <h2 className="text-2xl mt-2">{summary?.total_receipts || 0}</h2>
            </div>
          </div>

          <div className="glass-card flex items-center gap-4">
            <div className="p-4 rounded-full" style={{ background: 'rgba(239, 68, 68, 0.2)', color: 'var(--danger)' }}>
              <TrendingUp size={24} />
            </div>
            <div>
              <p className="text-sm font-bold text-secondary">Avg. per Receipt</p>
              <h2 className="text-2xl mt-2">${summary?.average_receipt_total?.toFixed(2) || '0.00'}</h2>
            </div>
          </div>
        </div>

        <div className="grid grid-cols-2">
          {/* Monthly Trend */}
          <div className="glass-card">
            <h3 className="text-xl mb-6">Spending by Month</h3>
            <div style={{ height: '300px' }}>
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={byMonth}>
                  <XAxis dataKey="month" stroke="var(--text-secondary)" />
                  <YAxis stroke="var(--text-secondary)" />
                  <Tooltip 
                    contentStyle={{ background: 'var(--bg-secondary)', border: '1px solid var(--border)', borderRadius: '8px' }}
                    itemStyle={{ color: 'var(--accent)' }}
                  />
                  <Bar dataKey="total_spent" fill="var(--accent)" radius={[4, 4, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </div>

          {/* Top Stores */}
          <div className="glass-card">
            <h3 className="text-xl mb-6">Top Stores</h3>
            <div style={{ height: '300px' }}>
              <ResponsiveContainer width="100%" height="100%">
                <PieChart>
                  <Pie
                    data={byStore.slice(0, 5)}
                    dataKey="total_spent"
                    nameKey="store"
                    cx="50%"
                    cy="50%"
                    innerRadius={60}
                    outerRadius={100}
                    paddingAngle={5}
                  >
                    {byStore.slice(0, 5).map((_entry, index) => (
                      <Cell key={`cell-${index}`} fill={COLORS[index % COLORS.length]} />
                    ))}
                  </Pie>
                  <Tooltip 
                    contentStyle={{ background: 'var(--bg-secondary)', border: '1px solid var(--border)', borderRadius: '8px' }}
                  />
                </PieChart>
              </ResponsiveContainer>
              <div className="flex justify-center gap-4 mt-4 flex-wrap">
                {byStore.slice(0, 5).map((store, i) => (
                  <div key={i} className="flex items-center gap-2 text-sm">
                    <div style={{ width: 12, height: 12, borderRadius: '50%', background: COLORS[i % COLORS.length] }}></div>
                    {store.store}
                  </div>
                ))}
              </div>
            </div>
          </div>
        </div>

        <div className="glass-card mt-8">
          <h3 className="text-xl mb-6">Top Purchased Items</h3>
          <div style={{ overflowX: 'auto' }}>
            <table style={{ width: '100%', textAlign: 'left', borderCollapse: 'collapse' }}>
              <thead>
                <tr style={{ borderBottom: '1px solid var(--border)' }}>
                  <th className="p-4 text-secondary font-medium">Item Name</th>
                  <th className="p-4 text-secondary font-medium">Quantity</th>
                  <th className="p-4 text-secondary font-medium">Total Spent</th>
                </tr>
              </thead>
              <tbody>
                {topItems.map((item, i) => (
                  <tr key={i} style={{ borderBottom: '1px solid var(--border)' }}>
                    <td className="p-4">{item.name}</td>
                    <td className="p-4">{item.total_quantity}</td>
                    <td className="p-4 font-bold">${item.total_spent?.toFixed(2) || '0.00'}</td>
                  </tr>
                ))}
                {topItems.length === 0 && (
                  <tr>
                    <td colSpan={3} className="p-4 text-center text-secondary">
                      No item data available.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </div>

      </main>
    </div>
  );
};
