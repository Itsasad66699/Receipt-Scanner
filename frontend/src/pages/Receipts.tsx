import React, { useState, useEffect } from 'react';
import { Sidebar } from '../components/Sidebar';
import { useAuth } from '../context/AuthContext';
import { UploadCloud, CheckCircle, Trash2 } from 'lucide-react';

export const Receipts: React.FC = () => {
  const { token } = useAuth();
  const [files, setFiles] = useState<File[]>([]);
  const [uploading, setUploading] = useState(false);
  const [receipts, setReceipts] = useState<any[]>([]);
  const [message, setMessage] = useState('');

  const fetchReceipts = async () => {
    try {
      const res = await fetch('/api/v1/receipts', {
        headers: { 'Authorization': `Bearer ${token}` }
      });
      const data = await res.json();
      setReceipts(data);
    } catch (e) {
      console.error(e);
    }
  };

  useEffect(() => {
    fetchReceipts();
  }, [token]);

  const handleUpload = async () => {
    if (files.length === 0) return;
    setUploading(true);
    setMessage('');

    const formData = new FormData();
    files.forEach(file => {
      formData.append('files', file);
    });

    try {
      const res = await fetch('/api/v1/receipts/scan/batch', {
        method: 'POST',
        headers: { 'Authorization': `Bearer ${token}` },
        body: formData
      });

      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Upload failed');
      
      setMessage(`Successfully processed ${data.succeeded} receipts. ${data.failed} failed.`);
      setFiles([]);
      fetchReceipts();
    } catch (e: any) {
      setMessage(`Error: ${e.message}`);
    } finally {
      setUploading(false);
    }
  };

  const deleteReceipt = async (id: number) => {
    if (!window.confirm('Are you sure you want to delete this receipt?')) return;
    try {
      const res = await fetch(`/api/v1/receipts/${id}`, {
        method: 'DELETE',
        headers: { 'Authorization': `Bearer ${token}` }
      });
      if (res.ok) {
        fetchReceipts();
      } else {
        const data = await res.json();
        alert(`Failed to delete: ${data.detail}`);
      }
    } catch (e) {
      console.error(e);
    }
  };

  return (
    <div className="app-container">
      <Sidebar />
      <main className="main-content">
        <div className="mb-8 flex justify-between items-center">
          <div>
            <h1 className="text-3xl font-bold">Receipts</h1>
            <p className="text-secondary">Upload and manage your receipts.</p>
          </div>
        </div>

        <div className="glass-card mb-8">
          <h2 className="text-xl mb-4">Batch Upload</h2>
          
          <div 
            className="border-2 border-dashed rounded-lg p-8 text-center mb-4"
            style={{ borderColor: 'var(--border)', background: 'rgba(255,255,255,0.02)' }}
          >
            <UploadCloud size={48} className="text-accent mx-auto mb-4" />
            <p className="mb-4">Drag and drop receipt images, or click to browse.</p>
            <input 
              type="file" 
              multiple 
              accept="image/*"
              onChange={(e) => setFiles(Array.from(e.target.files || []))}
              style={{ display: 'block', margin: '0 auto', maxWidth: '300px' }}
            />
            {files.length > 0 && (
              <p className="mt-4 text-sm text-accent">{files.length} files selected.</p>
            )}
          </div>

          <button 
            className="btn-primary" 
            onClick={handleUpload} 
            disabled={files.length === 0 || uploading}
          >
            {uploading ? 'Processing...' : 'Upload Receipts'}
          </button>
          
          {message && <p className="mt-4 text-sm text-success">{message}</p>}
        </div>

        <div className="glass-card">
          <h2 className="text-xl mb-4">Recent Receipts</h2>
          
          <div style={{ overflowX: 'auto' }}>
            <table style={{ width: '100%', textAlign: 'left', borderCollapse: 'collapse' }}>
              <thead>
                <tr style={{ borderBottom: '1px solid var(--border)' }}>
                  <th className="p-4 text-secondary font-medium">Date</th>
                  <th className="p-4 text-secondary font-medium">Store</th>
                  <th className="p-4 text-secondary font-medium">Total</th>
                  <th className="p-4 text-secondary font-medium">Status</th>
                  <th className="p-4 text-secondary font-medium text-right">Actions</th>
                </tr>
              </thead>
              <tbody>
                {receipts.map((r, i) => (
                  <tr key={i} style={{ borderBottom: '1px solid var(--border)' }}>
                    <td className="p-4">{r.date || 'Unknown'}</td>
                    <td className="p-4">{r.store || 'Unknown'}</td>
                    <td className="p-4 font-bold">${r.grand_total?.toFixed(2) || '0.00'}</td>
                    <td className="p-4 flex items-center gap-2 text-success">
                      <CheckCircle size={16} /> Extracted
                    </td>
                    <td className="p-4 text-right">
                      <button 
                        onClick={() => deleteReceipt(r.id)}
                        className="text-red-500 hover:text-red-400 transition-colors p-2 rounded hover:bg-red-500/10"
                        title="Delete receipt"
                      >
                        <Trash2 size={18} />
                      </button>
                    </td>
                  </tr>
                ))}
                {receipts.length === 0 && (
                  <tr>
                    <td colSpan={5} className="p-4 text-center text-secondary">
                      No receipts found. Upload some to get started!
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
