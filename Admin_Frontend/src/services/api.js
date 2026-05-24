import axios from 'axios';

// 1. Create the Axios instance
const apiClient = axios.create({
  // Vite exposes env variables via import.meta.env
  baseURL: import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000',
  timeout: 10000, // 10 second timeout to prevent hanging requests
  headers: {
    'Content-Type': 'application/json',
  },
});

// 2. Add interceptors for robust error handling
apiClient.interceptors.response.use(
  // Automatically extract 'data' so components don't have to call response.data
  (response) => response.data,
  (error) => {
    if (error.response) {
      // The server responded with a status outside the 2xx range
      console.error(`[API Error ${error.response.status}]:`, error.response.data);
      if (error.response.status >= 500) {
        console.error("Critical Server Error. The backend might be offline.");
      }
    } else if (error.request) {
      // The request was made but no response was received (Timeout, CORS, Network Down)
      console.error("[Network Error]: No response received from the server. Check if FastAPI is running.");
    } else {
      // Something happened in setting up the request
      console.error("[Request Setup Error]:", error.message);
    }

    // Reject the promise so the specific component can catch it and show UI feedback
    return Promise.reject(error);
  }
);

// ----------------------------------------------------------------------
// 3. EXPORTED METHODS FOR CORE ENDPOINTS
// ----------------------------------------------------------------------

// --- Dashboard & Global Stats ---

export const fetchGlobalStats = async () => {
  try {
    return await apiClient.get('/api/admin/stats');
  } catch (error) {
    console.error("Error in fetchGlobalStats:", error);
    return null;
  }
};

export const fetchMonitoredAgents = async () => {
  try {
    return await apiClient.get('/api/admin/agents');
  } catch (error) {
    console.error("Error in fetchMonitoredAgents:", error);
    return [];
  }
};

// --- Employee Specific Overview ---

export const fetchAgentStats = async (agentId) => {
  try {
    return await apiClient.get(`/api/admin/stats/${agentId}`);
  } catch (error) {
    console.error(`Error in fetchAgentStats for agent ${agentId}:`, error);
    return null;
  }
};

export const fetchAgentLogs = async (agentId) => {
  try {
    return await apiClient.get(`/api/admin/logs/${agentId}`);
  } catch (error) {
    console.error(`Error in fetchAgentLogs for agent ${agentId}:`, error);
    return [];
  }
};

export const fetchAgentScreenshots = async (agentId) => {
  try {
    return await apiClient.get(`/api/admin/screenshots/${agentId}`);
  } catch (error) {
    console.error(`Error in fetchAgentScreenshots for agent ${agentId}:`, error);
    return [];
  }
};

export const fetchLatestScreenshot = async (agentId) => {
  try {
    return await apiClient.get(`/api/admin/screenshot/${agentId}/latest`);
  } catch (error) {
    console.error(`Error in fetchLatestScreenshot for agent ${agentId}:`, error);
    return null;
  }
};

// --- Basic Commands ---

export const issueCommand = async (agentId, commandString) => {
  try {
    return await apiClient.post('/api/admin/command', {
      agent_id: agentId,
      command_string: commandString
    });
  } catch (error) {
    console.error("Error in issueCommand:", error);
    return null;
  }
};

// --- Remote Control Terminal ---

export const issueRemoteCommand = async (agentId, commandString) => {
  try {
    return await apiClient.post('/api/remote-commands/issue', {
      agent_id: agentId,
      command_string: commandString,
      issued_by: "Admin Dashboard"
    });
  } catch (error) {
    console.error("Error in issueRemoteCommand:", error);
    return null;
  }
};

export const fetchCommandHistory = async (params = {}) => {
  try {
    // params can include agent_id, status, limit, offset
    return await apiClient.get('/api/remote-commands/history', { params });
  } catch (error) {
    console.error("Error in fetchCommandHistory:", error);
    return { commands: [], total: 0 };
  }
};

export const fetchCommandDetail = async (commandId) => {
  try {
    return await apiClient.get(`/api/remote-commands/${commandId}`);
  } catch (error) {
    console.error(`Error in fetchCommandDetail for command ${commandId}:`, error);
    return null;
  }
};

// --- Notifications ---

export const fetchNotifications = async () => {
  try {
    return await apiClient.get('/api/admin/notifications');
  } catch (error) {
    console.error("Error in fetchNotifications:", error);
    return [];
  }
};

export const createNotification = async (payload) => {
  try {
    // payload should be { message, type }
    return await apiClient.post('/api/admin/notifications', payload);
  } catch (error) {
    console.error("Error in createNotification:", error);
    return null;
  }
};

export const markNotificationAsRead = async (notificationId) => {
  try {
    return await apiClient.post(`/api/admin/notifications/${notificationId}/read`);
  } catch (error) {
    console.error(`Error in markNotificationAsRead for notification ${notificationId}:`, error);
    return null;
  }
};

export const markAllNotificationsRead = async () => {
  try {
    return await apiClient.post('/api/admin/notifications/read-all');
  } catch (error) {
    console.error("Error in markAllNotificationsRead:", error);
    return null;
  }
};

export const deleteAllNotifications = async () => {
  try {
    return await apiClient.delete('/api/admin/notifications/delete-all');
  } catch (error) {
    console.error("Error in deleteAllNotifications:", error);
    return null;
  }
};

// --- Gap Placeholder Endpoints ---
// These endpoints are expected by the UI but may not be fully implemented in the backend yet.

export const fetchGlobalFlaggedProcesses = async () => {
  try {
    return await apiClient.get('/api/admin/processes/flagged');
  } catch (error) {
    console.error("Error in fetchGlobalFlaggedProcesses:", error);
    return [];
  }
};

export const fetchAgentProcesses = async (agentId) => {
  try {
    return await apiClient.get(`/api/admin/processes/${agentId}`);
  } catch (error) {
    console.error(`Error in fetchAgentProcesses for agent ${agentId}:`, error);
    return [];
  }
};

export const killProcess = async (pid, agentId = null) => {
  try {
    const payload = agentId ? { agent_id: agentId } : {};
    return await apiClient.post(`/api/admin/processes/${pid}/kill`, payload);
  } catch (error) {
    console.error(`Error in killProcess for PID ${pid}:`, error);
    return null;
  }
};

// Request a live screenshot from the agent (queues command)
export const requestAgentScreenshot = async (agentId) => {
  try {
    return await apiClient.post(`/api/admin/screenshot/${agentId}`);
  } catch (error) {
    console.error(`Error in requestAgentScreenshot for agent ${agentId}:`, error);
    return null;
  }
};

// Download generated PDF report for a specific agent
export const downloadAgentReport = async (agentId) => {
  try {
    // Ask axios to return binary data. The interceptor above automatically returns response.data,
    // so we need to call axios directly to get the full response blob.
    const base = import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000';
    const raw = await axios.get(`${base}/api/admin/report/${agentId}`, {
      responseType: 'blob',
      timeout: 30000,
      headers: { 'Content-Type': 'application/pdf' }
    });
    return raw.data;
  } catch (error) {
    console.error(`Error in downloadAgentReport for agent ${agentId}:`, error);
    return null;
  }
};

// --- Process Blocklist ---

export const fetchBlocklist = async () => {
  try {
    return await apiClient.get('/api/admin/blocklist');
  } catch (error) {
    console.error("Error in fetchBlocklist:", error);
    return [];
  }
};

export const addToBlocklist = async (processName) => {
  try {
    return await apiClient.post('/api/admin/blocklist', { process_name: processName });
  } catch (error) {
    console.error("Error in addToBlocklist:", error);
    return null;
  }
};

export const removeFromBlocklist = async (id) => {
  try {
    return await apiClient.delete(`/api/admin/blocklist/${id}`);
  } catch (error) {
    console.error("Error in removeFromBlocklist:", error);
    return null;
  }
};

// Expose the raw client for any custom needs
export default apiClient;
