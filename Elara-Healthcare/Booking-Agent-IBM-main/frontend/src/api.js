const API_URL = (import.meta.env.VITE_API_URL || 'http://localhost:8000').replace(/\/$/, '');

class ApiError extends Error {
  constructor(message, status) {
    super(message);
    this.status = status;
  }
}

async function request(path, options = {}) {
  let res;
  try {
    res = await fetch(`${API_URL}${path}`, {
      ...options,
      headers: {
        'Content-Type': 'application/json',
        ...(options.headers || {}),
      },
    });
  } catch {
    throw new ApiError(
      "Couldn't reach the booking service. Check your connection and try again.",
      0
    );
  }

  let body = null;
  const text = await res.text();
  if (text) {
    try {
      body = JSON.parse(text);
    } catch {
      body = null;
    }
  }

  if (!res.ok) {
    const detail = body?.detail;
    const message = Array.isArray(detail)
      ? detail.map((d) => d.msg).join(', ')
      : detail || 'Something went wrong. Please try again.';
    throw new ApiError(message, res.status);
  }

  return body;
}

function authHeaders(token) {
  return token ? { Authorization: `Bearer ${token}` } : {};
}

const get = (path, token) => request(path, { method: 'GET', headers: authHeaders(token) });
const send = (method, path, body, token) =>
  request(path, {
    method,
    headers: authHeaders(token),
    body: body === undefined ? undefined : JSON.stringify(body),
  });

// ---- Auth ----
export const login = (email, password) => send('POST', '/auth/login', { email, password });
export const getMe = (token) => get('/auth/me', token);
export const registerPatient = ({ email, password, name }) =>
  send('POST', '/auth/register', { email, password, name });

// Creates an admin/nurse login. Either an admin's token or the admin key works.
export const signupStaff = ({ email, password, role, name, adminKey, token }) =>
  request('/auth/signup', {
    method: 'POST',
    headers: { ...authHeaders(token), ...(adminKey ? { 'X-Admin-Key': adminKey } : {}) },
    body: JSON.stringify({ email, password, role, name }),
  });

// ---- Doctors & availability ----
export const listDoctors = () => get('/doctors');
export const getAvailability = (doctorId, date) =>
  get(`/doctors/${encodeURIComponent(doctorId)}/availability?date=${encodeURIComponent(date)}`);
export const adminListDoctors = (token) => get('/admin/doctors', token);
export const createDoctor = (token, payload) => send('POST', '/doctors', payload, token);
export const createDoctorAccount = (token, doctorId, payload) =>
  send('POST', `/doctors/${encodeURIComponent(doctorId)}/account`, payload, token);
export const deleteDoctor = (token, doctorId) =>
  send('DELETE', `/doctors/${encodeURIComponent(doctorId)}`, undefined, token);

// ---- Bookings ----
export const createBooking = (payload, token) => send('POST', '/bookings', payload, token);
export const getBooking = (bookingId) => get(`/bookings/${encodeURIComponent(bookingId.trim())}`);
export const myBookings = (token) => get('/bookings/mine', token);
export const cancelBooking = (bookingId, { token, email } = {}) =>
  send('POST', `/bookings/${encodeURIComponent(bookingId)}/cancel`, { customer_email: email || null }, token);
export const rescheduleBooking = (bookingId, { start, end, token, email }) =>
  send(
    'POST',
    `/bookings/${encodeURIComponent(bookingId)}/reschedule`,
    { start_time: start, end_time: end, customer_email: email || null },
    token
  );

// Staff
export const listBookings = (token, statusFilter) =>
  get(`/bookings${statusFilter ? `?status=${statusFilter}` : ''}`, token);
export const updateBookingStatus = (token, bookingId, status) =>
  send('PATCH', `/bookings/${encodeURIComponent(bookingId)}/status`, { status }, token);
export const deleteBooking = (token, bookingId) =>
  send('DELETE', `/bookings/${encodeURIComponent(bookingId)}`, undefined, token);
export const runReminders = (token) => send('POST', '/reminders/run', undefined, token);

// ---- Patients, prescriptions, messages ----
export const listPatients = (token) => get('/patients', token);
export const myDoctors = (token) => get('/my/doctors', token);
export const myPrescriptions = (token) => get('/prescriptions/mine', token);
export const listPrescriptions = (token, patientEmail) =>
  get(`/prescriptions?patient_email=${encodeURIComponent(patientEmail)}`, token);
export const createPrescription = (token, payload) => send('POST', '/prescriptions', payload, token);

export const messageThreads = (token) => get('/messages/threads', token);
export const messageThread = (token, otherId) =>
  get(`/messages/with/${encodeURIComponent(otherId)}`, token);
export const sendMessage = (token, recipientId, content) =>
  send('POST', '/messages', { recipient_id: recipientId, content }, token);

// ---- Emergency / pregnancy escalations ----
export const listEscalations = (token, status = 'open') =>
  get(`/escalations?status=${status}`, token);
export const escalationMessages = (token, id) =>
  get(`/escalations/${encodeURIComponent(id)}/messages`, token);
export const staffReply = (token, id, content) =>
  send('POST', `/escalations/${encodeURIComponent(id)}/messages`, { content }, token);
export const resolveEscalation = (token, id, note) =>
  send('POST', `/escalations/${encodeURIComponent(id)}/resolve`, { note: note || null }, token);

// Patient side of a hand-off. The case id (from the chat response) is the access token.
export const getEscalationThread = (id) => get(`/public/escalations/${encodeURIComponent(id)}`);
export const sendEscalationMessage = (id, content) =>
  send('POST', `/public/escalations/${encodeURIComponent(id)}/messages`, { content });

// ---- AI assistants ----
export const sendChat = (messages, token) => send('POST', '/public/chat', { messages }, token);
export const agentQuery = (token, query) => send('POST', '/agent/query', { query }, token);

export { ApiError };
