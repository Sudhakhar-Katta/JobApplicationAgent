import React, { useEffect, useMemo, useState } from "react";
import { createRoot } from "react-dom/client";
import { Briefcase, Check, FileText, RefreshCw, Settings, UploadCloud } from "lucide-react";
import "./styles.css";

const API = "http://localhost:8000/api";

async function api(path, options = {}) {
  const response = await fetch(`${API}${path}`, options);
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw new Error(data.detail || `Request failed: ${response.status}`);
  }
  return data;
}

const profileFields = [
  "first_name",
  "last_name",
  "email",
  "phone",
  "location",
  "linkedin",
  "github",
  "website",
  "school",
  "degree",
  "major",
  "grad_date",
  "work_authorized",
  "needs_sponsorship",
  "gender",
  "race",
  "veteran",
  "disability",
  "resume_path",
];

function StatusBadge({ status }) {
  return <span className={`badge ${status || "pending"}`}>{status || "pending"}</span>;
}

function UploadProfile() {
  const [profile, setProfile] = useState(null);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");

  const load = async () => {
    const data = await api("/profile");
    setProfile(data.profile);
  };

  useEffect(() => {
    load().catch((error) => setMessage(error.message));
  }, []);

  const upload = async (file) => {
    if (!file) return;
    setBusy(true);
    setMessage("Extracting profile with Ollama...");
    const form = new FormData();
    form.append("file", file);
    try {
      const data = await api("/resume", { method: "POST", body: form });
      setProfile(data.profile);
      setMessage("Profile extracted. Review and save any edits.");
    } catch (error) {
      setMessage(error.message);
    } finally {
      setBusy(false);
    }
  };

  const save = async () => {
    setBusy(true);
    try {
      const data = await api("/profile", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(profile),
      });
      setProfile(data.profile);
      setMessage("Profile saved.");
    } catch (error) {
      setMessage(error.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="panel">
      <div className="sectionHeader">
        <h2>Upload & Profile</h2>
        <button onClick={save} disabled={!profile || busy}>
          <Check size={16} /> Save
        </button>
      </div>
      <label
        className="dropzone"
        onDragOver={(event) => event.preventDefault()}
        onDrop={(event) => {
          event.preventDefault();
          upload(event.dataTransfer.files?.[0]);
        }}
      >
        <UploadCloud size={24} />
        <span>Drop a PDF resume or choose a file</span>
        <input type="file" accept="application/pdf" onChange={(event) => upload(event.target.files?.[0])} />
      </label>
      {message && <p className="message">{message}</p>}
      {profile && (
        <div className="formGrid">
          {profileFields.map((field) => (
            <label key={field} className={field === "resume_path" ? "wide" : ""}>
              <span>{field.replaceAll("_", " ")}</span>
              {typeof profile[field] === "boolean" ? (
                <input
                  type="checkbox"
                  checked={Boolean(profile[field])}
                  onChange={(event) => setProfile({ ...profile, [field]: event.target.checked })}
                />
              ) : (
                <input
                  value={profile[field] || ""}
                  onChange={(event) => setProfile({ ...profile, [field]: event.target.value })}
                />
              )}
            </label>
          ))}
        </div>
      )}
    </section>
  );
}

function JobsDashboard() {
  const [jobs, setJobs] = useState([]);
  const [selected, setSelected] = useState(new Set());
  const [filters, setFilters] = useState({
    seasons: "summer",
    titles: "software",
    ats: "greenhouse",
    sponsorship: "",
    auto_fillable_only: true,
  });
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);

  const load = async () => {
    const data = await api("/jobs");
    setJobs(data.jobs);
  };

  useEffect(() => {
    load().catch((error) => setMessage(error.message));
  }, []);

  const visibleJobs = useMemo(() => {
    return jobs.filter((job) => {
      if (filters.ats && job.ats !== filters.ats) return false;
      if (filters.sponsorship && job.sponsorship !== filters.sponsorship) return false;
      return true;
    });
  }, [jobs, filters.ats, filters.sponsorship]);

  const fetchJobs = async () => {
    setBusy(true);
    setMessage("Fetching jobs...");
    try {
      const data = await api("/jobs/fetch", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          seasons: filters.seasons,
          titles: filters.titles,
          auto_fillable_only: filters.auto_fillable_only,
        }),
      });
      setJobs(data.jobs);
      setSelected(new Set());
      setMessage(`Fetched ${data.count} jobs.`);
    } catch (error) {
      setMessage(error.message);
    } finally {
      setBusy(false);
    }
  };

  const apply = async () => {
    setBusy(true);
    try {
      const data = await api("/apply", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ job_ids: Array.from(selected) }),
      });
      setMessage(data.message);
    } catch (error) {
      setMessage(error.message);
    } finally {
      setBusy(false);
    }
  };

  const toggle = (id) => {
    const next = new Set(selected);
    next.has(id) ? next.delete(id) : next.add(id);
    setSelected(next);
  };

  return (
    <section className="panel">
      <div className="sectionHeader">
        <h2>Jobs Dashboard</h2>
        <div className="actions">
          <button onClick={fetchJobs} disabled={busy}>
            <RefreshCw size={16} /> Fetch
          </button>
          <button onClick={apply} disabled={busy || selected.size === 0}>
            <Briefcase size={16} /> Apply to selected
          </button>
        </div>
      </div>
      <div className="filters">
        <label>
          <span>Season</span>
          <input value={filters.seasons} onChange={(e) => setFilters({ ...filters, seasons: e.target.value })} />
        </label>
        <label>
          <span>Title keywords</span>
          <input value={filters.titles} onChange={(e) => setFilters({ ...filters, titles: e.target.value })} />
        </label>
        <label>
          <span>ATS</span>
          <select value={filters.ats} onChange={(e) => setFilters({ ...filters, ats: e.target.value })}>
            <option value="">All</option>
            <option value="greenhouse">Greenhouse</option>
            <option value="ashby">Ashby</option>
            <option value="lever">Lever</option>
            <option value="other">Other</option>
          </select>
        </label>
        <label className="checkLabel">
          <input
            type="checkbox"
            checked={filters.auto_fillable_only}
            onChange={(e) => setFilters({ ...filters, auto_fillable_only: e.target.checked })}
          />
          <span>Auto-fillable only</span>
        </label>
      </div>
      {message && <p className="message">{message}</p>}
      <div className="tableWrap">
        <table>
          <thead>
            <tr>
              <th></th>
              <th>Company</th>
              <th>Role</th>
              <th>Location</th>
              <th>ATS</th>
              <th>Status</th>
            </tr>
          </thead>
          <tbody>
            {visibleJobs.map((job) => (
              <tr key={job.id}>
                <td>
                  <input
                    type="checkbox"
                    checked={selected.has(job.id)}
                    onChange={() => toggle(job.id)}
                    disabled={job.ats !== "greenhouse"}
                  />
                </td>
                <td>{job.company}</td>
                <td>
                  <a href={job.url} target="_blank" rel="noreferrer">
                    {job.title}
                  </a>
                </td>
                <td>{(job.locations || []).join(", ")}</td>
                <td>{job.ats}</td>
                <td>
                  <StatusBadge status={job.status} />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

function ReviewQueue() {
  const [applications, setApplications] = useState([]);
  const [message, setMessage] = useState("");

  const load = async () => {
    const data = await api("/applications");
    setApplications(data.applications);
  };

  useEffect(() => {
    load().catch((error) => setMessage(error.message));
    const id = setInterval(() => load().catch(() => {}), 2500);
    return () => clearInterval(id);
  }, []);

  const saveDrafts = async (application) => {
    try {
      const data = await api(`/applications/${application.id}/drafts`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(application.drafted_answers || {}),
      });
      setApplications((items) => items.map((item) => (item.id === application.id ? data.application : item)));
      setMessage("Drafts saved.");
    } catch (error) {
      setMessage(error.message);
    }
  };

  return (
    <section className="panel">
      <div className="sectionHeader">
        <h2>Review Queue</h2>
        <button onClick={load}>
          <RefreshCw size={16} /> Refresh
        </button>
      </div>
      {message && <p className="message">{message}</p>}
      <div className="queue">
        {applications.map((application) => (
          <article key={application.id} className="jobCard">
            <div className="cardTop">
              <div>
                <strong>{application.company}</strong>
                <span>{application.title}</span>
              </div>
              <StatusBadge status={application.status} />
            </div>
            <p>{application.message}</p>
            <div className="miniGrid">
              {Object.entries(application.filled_fields || {}).map(([field, value]) => (
                <span key={field}>
                  {field.replaceAll("_", " ")}: {value ? "ready" : "missing"}
                </span>
              ))}
            </div>
            {Object.keys(application.drafted_answers || {}).length > 0 && (
              <div className="drafts">
                {Object.entries(application.drafted_answers).map(([question, answer]) => (
                  <label key={question}>
                    <span>{question}</span>
                    <textarea
                      value={answer}
                      onChange={(event) =>
                        setApplications((items) =>
                          items.map((item) =>
                            item.id === application.id
                              ? {
                                  ...item,
                                  drafted_answers: {
                                    ...item.drafted_answers,
                                    [question]: event.target.value,
                                  },
                                }
                              : item,
                          ),
                        )
                      }
                    />
                  </label>
                ))}
                <button onClick={() => saveDrafts(application)}>
                  <Check size={16} /> Save drafts
                </button>
              </div>
            )}
          </article>
        ))}
      </div>
    </section>
  );
}

function SettingsPage() {
  const [settings, setSettings] = useState(null);
  const [message, setMessage] = useState("");

  useEffect(() => {
    api("/settings")
      .then((data) => setSettings(data.settings))
      .catch((error) => setMessage(error.message));
  }, []);

  const save = async () => {
    try {
      const data = await api("/settings", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(settings),
      });
      setSettings(data.settings);
      setMessage("Settings saved.");
    } catch (error) {
      setMessage(error.message);
    }
  };

  if (!settings) return <section className="panel">{message || "Loading..."}</section>;
  const filters = settings.default_filters || {};
  return (
    <section className="panel narrow">
      <div className="sectionHeader">
        <h2>Settings</h2>
        <button onClick={save}>
          <Check size={16} /> Save
        </button>
      </div>
      <div className="formGrid one">
        <label>
          <span>Ollama model</span>
          <input value={settings.ollama_model || ""} onChange={(e) => setSettings({ ...settings, ollama_model: e.target.value })} />
        </label>
        <label>
          <span>Repo</span>
          <input value={settings.repo || ""} onChange={(e) => setSettings({ ...settings, repo: e.target.value })} />
        </label>
        <label>
          <span>Branch</span>
          <input value={settings.branch || ""} onChange={(e) => setSettings({ ...settings, branch: e.target.value })} />
        </label>
        <label>
          <span>Default seasons</span>
          <input
            value={(filters.seasons || []).join(",")}
            onChange={(e) =>
              setSettings({
                ...settings,
                default_filters: { ...filters, seasons: e.target.value.split(",").map((v) => v.trim()).filter(Boolean) },
              })
            }
          />
        </label>
        <label>
          <span>Default titles</span>
          <input
            value={(filters.titles || []).join(",")}
            onChange={(e) =>
              setSettings({
                ...settings,
                default_filters: { ...filters, titles: e.target.value.split(",").map((v) => v.trim()).filter(Boolean) },
              })
            }
          />
        </label>
      </div>
      {message && <p className="message">{message}</p>}
    </section>
  );
}

function App() {
  const [tab, setTab] = useState("profile");
  const tabs = [
    ["profile", FileText, "Profile"],
    ["jobs", Briefcase, "Jobs"],
    ["review", Check, "Review"],
    ["settings", Settings, "Settings"],
  ];
  return (
    <main>
      <aside>
        <h1>Job Application Agent</h1>
        <nav>
          {tabs.map(([id, Icon, label]) => (
            <button key={id} className={tab === id ? "active" : ""} onClick={() => setTab(id)}>
              <Icon size={17} /> {label}
            </button>
          ))}
        </nav>
      </aside>
      <div className="content">
        {tab === "profile" && <UploadProfile />}
        {tab === "jobs" && <JobsDashboard />}
        {tab === "review" && <ReviewQueue />}
        {tab === "settings" && <SettingsPage />}
      </div>
    </main>
  );
}

createRoot(document.getElementById("root")).render(<App />);
