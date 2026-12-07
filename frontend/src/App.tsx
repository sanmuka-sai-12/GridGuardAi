import { useState } from 'react';
import { AppShell } from './components/layout/AppShell';
import { AuthProvider } from './hooks/useAuth';
import { ComparisonPage } from './pages/ComparisonPage';
import { DigitalTwinPage } from './pages/DigitalTwinPage';
import { ForecastingPage } from './pages/ForecastingPage';
import { HistoryPage } from './pages/HistoryPage';
import { MilpPage } from './pages/MilpPage';
import { MonitoringPage } from './pages/MonitoringPage';
import { OverviewPage } from './pages/OverviewPage';
import { QuantumPage } from './pages/QuantumPage';
import { ResiliencePage } from './pages/ResiliencePage';
import { ScenariosPage } from './pages/ScenariosPage';
import { SettingsPage } from './pages/SettingsPage';
import type { NavTabId } from './types/gridguard';

function DashboardRouter() {
  const [activeTab, setActiveTab] = useState<NavTabId>('overview');

  return (
    <AppShell activeTab={activeTab} onSelectTab={setActiveTab}>
      {activeTab === 'overview' && <OverviewPage onNavigate={setActiveTab} />}
      {activeTab === 'forecasting' && <ForecastingPage />}
      {activeTab === 'digital_twin' && <DigitalTwinPage />}
      {activeTab === 'scenarios' && <ScenariosPage />}
      {activeTab === 'milp' && <MilpPage />}
      {activeTab === 'quantum' && <QuantumPage />}
      {activeTab === 'comparison' && <ComparisonPage />}
      {activeTab === 'resilience' && <ResiliencePage />}
      {activeTab === 'history' && <HistoryPage />}
      {activeTab === 'monitoring' && <MonitoringPage />}
      {activeTab === 'settings' && <SettingsPage />}
    </AppShell>
  );
}

export default function App() {
  return (
    <AuthProvider>
      <DashboardRouter />
    </AuthProvider>
  );
}
