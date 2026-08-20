/**
 * Claude Opus 5.0 & Fable 5.0 Coding Assistant (ADK) Frontend Application Logic
 * Featuring Persistent Conversation Memory, Multi-Session History, Codebase Memory,
 * Light & Dark Themes, Copy Response Actions, and Real-Time SSE Streaming.
 */

document.addEventListener('DOMContentLoaded', () => {
  // Top Header & Nav Elements
  const headerProject = document.getElementById('header-project');
  const headerLocation = document.getElementById('header-location');
  const sessionTitleDisplay = document.getElementById('session-title-display');
  const btnSessionDropdown = document.getElementById('btn-session-dropdown');
  const sessionDropdownMenu = document.getElementById('session-dropdown-menu');
  const sessionDropdownList = document.getElementById('session-dropdown-list');
  const sessionDropdownSearch = document.getElementById('session-dropdown-search');
  const btnDropdownNewChat = document.getElementById('btn-dropdown-new-chat');

  const btnNewChat = document.getElementById('btn-new-chat');
  const btnOpenHistory = document.getElementById('btn-open-history');
  const headerSessionsCount = document.getElementById('header-sessions-count');
  const selectModel = document.getElementById('select-model');
  const btnReview = document.getElementById('btn-review');
  const btnOpenSearch = document.getElementById('btn-open-search');
  const btnStats = document.getElementById('btn-stats');
  const btnThemeToggle = document.getElementById('btn-theme-toggle');
  const themeIcon = document.getElementById('theme-icon');
  const btnClear = document.getElementById('btn-clear');

  // Sidebar Elements
  const inputRepoPath = document.getElementById('input-repo-path');
  const btnScanRepo = document.getElementById('btn-scan-repo');
  const repoNameDisplay = document.getElementById('repo-name-display');
  const repoLocDisplay = document.getElementById('repo-loc-display');
  const repoMemoryDisplay = document.getElementById('repo-memory-display');
  const repoLanguagesBadges = document.getElementById('repo-languages-badges');
  const repoFileCount = document.getElementById('repo-file-count');

  const tabBtnTree = document.getElementById('tab-btn-tree');
  const tabBtnDocs = document.getElementById('tab-btn-docs');
  const tabBtnSessions = document.getElementById('tab-btn-sessions');
  const tabContentTree = document.getElementById('tab-content-tree');
  const tabContentDocs = document.getElementById('tab-content-docs');
  const tabContentSessions = document.getElementById('tab-content-sessions');

  const fileTreeList = document.getElementById('file-tree-list');
  const keyDocsList = document.getElementById('key-docs-list');
  const sessionsList = document.getElementById('sessions-list');
  const btnSidebarNewSession = document.getElementById('btn-sidebar-new-session');

  // Chat Feed & Input
  const chatMessages = document.getElementById('chat-messages');
  const welcomeHero = document.getElementById('welcome-hero');
  const chatForm = document.getElementById('chat-form');
  const chatInput = document.getElementById('chat-input');
  const btnSend = document.getElementById('btn-send');

  // Modals & Drawers
  const historyModal = document.getElementById('history-modal');
  const btnCloseHistory = document.getElementById('btn-close-history');
  const btnModalNewChat = document.getElementById('btn-modal-new-chat');
  const historyModalSearch = document.getElementById('history-modal-search');
  const historyModalList = document.getElementById('history-modal-list');

  const statsModal = document.getElementById('stats-modal');
  const btnCloseStats = document.getElementById('btn-close-stats');
  const statsInputTokens = document.getElementById('stats-input-tokens');
  const statsOutputTokens = document.getElementById('stats-output-tokens');
  const statsToolCalls = document.getElementById('stats-tool-calls');
  const statsTurns = document.getElementById('stats-turns');

  const searchModal = document.getElementById('search-modal');
  const btnCloseSearch = document.getElementById('btn-close-search');
  const searchModalInput = document.getElementById('search-modal-input');
  const searchResultsList = document.getElementById('search-results-list');

  const codeDrawer = document.getElementById('code-drawer');
  const btnCloseDrawer = document.getElementById('btn-close-drawer');
  const codeDrawerFilename = document.getElementById('code-drawer-filename');
  const codeDrawerMeta = document.getElementById('code-drawer-meta');
  const codeDrawerContent = document.getElementById('code-drawer-content');
  const btnCopyCode = document.getElementById('btn-copy-code');

  let isGenerating = false;
  let activeSessionId = null;
  let cachedSessions = [];

  // Theme Management (Light / Dark)
  initTheme();

  function initTheme() {
    const savedTheme = localStorage.getItem('claude_theme') || 'dark';
    applyTheme(savedTheme);
  }

  function applyTheme(theme) {
    if (theme === 'light') {
      document.documentElement.classList.remove('dark');
      document.documentElement.classList.add('light');
      document.body.classList.remove('dark');
      document.body.classList.add('light');
      if (themeIcon) {
        themeIcon.setAttribute('data-lucide', 'moon');
        themeIcon.className = 'w-4 h-4 text-indigo-500';
      }
      localStorage.setItem('claude_theme', 'light');
    } else {
      document.documentElement.classList.remove('light');
      document.documentElement.classList.add('dark');
      document.body.classList.remove('light');
      document.body.classList.add('dark');
      if (themeIcon) {
        themeIcon.setAttribute('data-lucide', 'sun');
        themeIcon.className = 'w-4 h-4 text-amber-400';
      }
      localStorage.setItem('claude_theme', 'dark');
    }
    if (window.lucide) window.lucide.createIcons();
  }

  if (btnThemeToggle) {
    btnThemeToggle.addEventListener('click', () => {
      const isLight = document.documentElement.classList.contains('light');
      applyTheme(isLight ? 'dark' : 'light');
    });
  }

  // Initialize Lucide Icons
  if (window.lucide) {
    window.lucide.createIcons();
  }

  // Configure Marked for code formatting
  if (window.marked) {
    window.marked.setOptions({
      highlight: function(code, lang) {
        if (window.hljs && lang && window.hljs.getLanguage(lang)) {
          try {
            return window.hljs.highlight(code, { language: lang }).value;
          } catch (__) {}
        }
        return window.hljs ? window.hljs.highlightAuto(code).value : code;
      },
      breaks: true
    });
  }

  // Initialize App
  initializeApp();

  async function initializeApp() {
    await fetchStatus();
    await loadSessionHistory();
    await refreshAllSessionViews();
    await fetchJetskiStatus();
  }


  async function fetchStatus() {
    try {
      const res = await fetch('/api/status');
      const data = await res.json();

      if (data.project_id && headerProject) headerProject.textContent = `Project: ${data.project_id}`;
      if (data.location_id && headerLocation) headerLocation.textContent = data.location_id;

      if (data.model_id && selectModel) {
        selectModel.value = data.model_id;
      }

      if (data.repo) {
        updateRepoUI(data.repo);
        loadFilesAndTree();
      }
      updateStatsUI(data.metrics);
    } catch (e) {
      console.error('Failed to fetch status:', e);
    }
  }

  async function loadSessionHistory() {
    try {
      const res = await fetch('/api/chat/history');
      if (!res.ok) return;
      const data = await res.json();

      activeSessionId = data.session_id;
      if (sessionTitleDisplay) {
        sessionTitleDisplay.textContent = data.title || 'New Conversation';
      }

      if (data.model_id && selectModel) {
        selectModel.value = data.model_id;
      }

      // Restore active codebase memory
      if (data.repo) {
        updateRepoUI(data.repo);
        loadFilesAndTree();
      } else if (data.repo_path && inputRepoPath) {
        inputRepoPath.value = data.repo_path;
      }

      // Render persisted message history
      if (data.messages && data.messages.length > 0) {
        if (welcomeHero) welcomeHero.classList.add('hidden');
        renderFullHistory(data.messages);
      } else {
        if (chatMessages && welcomeHero) {
          chatMessages.innerHTML = '';
          chatMessages.appendChild(welcomeHero);
          welcomeHero.classList.remove('hidden');
        }
      }
    } catch (err) {
      console.error('Failed to load session history:', err);
    }
  }

  function renderFullHistory(messages) {
    if (!chatMessages) return;
    chatMessages.innerHTML = '';

    messages.forEach(msg => {
      const role = msg.role;
      const content = msg.content;

      if (role === 'user') {
        if (Array.isArray(content) && content.every(c => c.type === 'tool_result')) {
          return;
        }

        let userText = '';
        if (typeof content === 'string') {
          userText = content;
        } else if (Array.isArray(content)) {
          content.forEach(b => {
            if (b.type === 'text') userText += b.text;
          });
        }

        if (userText.trim()) {
          appendUserMessage(userText);
        }
      } else if (role === 'assistant') {
        let assistantText = '';
        const toolCalls = [];

        if (typeof content === 'string') {
          assistantText = content;
        } else if (Array.isArray(content)) {
          content.forEach(b => {
            if (b.type === 'text') assistantText += b.text;
            if (b.type === 'tool_use') toolCalls.push(b);
          });
        }

        const card = createAssistantCard(assistantText);
        const textContainer = card.querySelector('.response-text-container');
        const toolsContainer = card.querySelector('.response-tools-container');

        if (toolCalls.length > 0 && toolsContainer) {
          toolCalls.forEach(tc => {
            const el = document.createElement('div');
            el.className = 'tool-call-card bg-dark-card border border-dark-border rounded-lg p-2 text-xs font-mono space-y-1';
            el.innerHTML = `
              <div class="flex items-center justify-between text-emerald-400">
                <span class="flex items-center gap-1.5">
                  <i data-lucide="check-circle" class="w-3.5 h-3.5"></i>
                  <span>Tool executed: <strong>${escapeHtml(tc.name)}</strong></span>
                </span>
                <span class="text-[10px] text-slate-500">done</span>
              </div>
              <div class="text-[11px] text-slate-400 truncate">${escapeHtml(JSON.stringify(tc.input || {}))}</div>
            `;
            toolsContainer.appendChild(el);
          });
        }

        if (textContainer) {
          textContainer.innerHTML = assistantText.trim()
            ? (window.marked ? window.marked.parse(assistantText) : assistantText)
            : '<span class="text-slate-400 text-xs italic">Tool reasoning complete.</span>';
          addCopyButtons(textContainer);
        }

        chatMessages.appendChild(card);
      }
    });

    if (window.lucide) window.lucide.createIcons();
    scrollToBottom();
  }

  async function refreshAllSessionViews() {
    try {
      const res = await fetch('/api/sessions');
      if (!res.ok) return;
      const data = await res.json();
      cachedSessions = data.sessions || [];
      activeSessionId = data.active_session_id || activeSessionId;

      if (headerSessionsCount) {
        headerSessionsCount.textContent = cachedSessions.length;
      }

      renderSidebarSessions(cachedSessions, activeSessionId);
      renderDropdownSessions(cachedSessions, activeSessionId);
      renderModalSessions(cachedSessions, activeSessionId);
    } catch (err) {
      console.error('Failed to refresh sessions:', err);
    }
  }

  function renderSidebarSessions(sessions, activeId, filterText = '') {
    if (!sessionsList) return;
    sessionsList.innerHTML = '';

    const filtered = sessions.filter(s => 
      !filterText || (s.title && s.title.toLowerCase().includes(filterText.toLowerCase()))
    );

    if (!filtered.length) {
      sessionsList.innerHTML = '<div class="text-slate-500 py-3 text-center text-xs">No conversations found.</div>';
      return;
    }

    filtered.forEach(sess => {
      const isActive = sess.session_id === activeId;
      const row = document.createElement('div');
      row.className = `p-2 rounded-lg border transition-all cursor-pointer group flex items-center justify-between ${
        isActive 
          ? 'bg-cyan-500/10 border-cyan-500/40 text-white shadow-sm' 
          : 'bg-dark-card/50 border-dark-border hover:border-slate-600 text-slate-300 hover:text-white'
      }`;

      const dateStr = sess.updated_at ? new Date(sess.updated_at * 1000).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }) : '';
      const isFable = (sess.model_id || '').includes('fable');
      const badgeColor = isFable ? 'bg-purple-500/20 text-purple-300' : 'bg-cyan-500/20 text-cyan-300';
      const modelShort = isFable ? 'Fable 5' : 'Opus 5';

      row.innerHTML = `
        <div class="flex items-center gap-2 overflow-hidden flex-1 pr-1">
          <i data-lucide="${isActive ? 'message-circle' : 'message-square'}" class="w-3.5 h-3.5 ${isActive ? 'text-cyan-400' : 'text-slate-400'} flex-shrink-0"></i>
          <div class="overflow-hidden truncate">
            <div class="font-medium text-xs truncate">${escapeHtml(sess.title || 'Untitled Session')}</div>
            <div class="text-[10px] text-slate-500 font-mono flex items-center gap-1.5 mt-0.5">
              <span class="px-1 py-0.2 rounded text-[9px] ${badgeColor}">${modelShort}</span>
              <span>•</span>
              <span>${sess.message_count || 0} msgs</span>
              <span>•</span>
              <span>${dateStr}</span>
            </div>
          </div>
        </div>
        <button class="btn-delete-session opacity-0 group-hover:opacity-100 p-1 hover:text-red-400 text-slate-500 rounded transition-opacity" title="Delete Session">
          <i data-lucide="trash-2" class="w-3 h-3"></i>
        </button>
      `;

      row.addEventListener('click', (e) => {
        if (e.target.closest('.btn-delete-session')) return;
        switchSession(sess.session_id);
      });

      const delBtn = row.querySelector('.btn-delete-session');
      if (delBtn) {
        delBtn.addEventListener('click', async (e) => {
          e.stopPropagation();
          if (confirm(`Delete conversation "${sess.title}"?`)) {
            await deleteSession(sess.session_id);
          }
        });
      }

      sessionsList.appendChild(row);
    });

    if (window.lucide) window.lucide.createIcons();
  }

  function renderDropdownSessions(sessions, activeId, filterText = '') {
    if (!sessionDropdownList) return;
    sessionDropdownList.innerHTML = '';

    const filtered = sessions.filter(s => 
      !filterText || (s.title && s.title.toLowerCase().includes(filterText.toLowerCase()))
    );

    if (!filtered.length) {
      sessionDropdownList.innerHTML = '<div class="text-slate-500 py-4 text-center text-xs">No matching conversations.</div>';
      return;
    }

    filtered.forEach(sess => {
      const isActive = sess.session_id === activeId;
      const item = document.createElement('div');
      item.className = `p-2 rounded-lg border transition-all cursor-pointer group flex items-center justify-between text-xs ${
        isActive 
          ? 'bg-cyan-500/15 border-cyan-500/40 text-white font-medium' 
          : 'bg-dark-bg/40 border-dark-border hover:bg-dark-hover text-slate-300 hover:text-white'
      }`;

      const dateStr = sess.updated_at ? new Date(sess.updated_at * 1000).toLocaleDateString([], { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' }) : '';
      const isFable = (sess.model_id || '').includes('fable');
      const badgeColor = isFable ? 'text-purple-400' : 'text-cyan-400';

      item.innerHTML = `
        <div class="flex items-center gap-2 overflow-hidden flex-1 pr-1">
          <i data-lucide="${isActive ? 'check' : 'message-square'}" class="w-3.5 h-3.5 ${isActive ? 'text-cyan-400' : 'text-slate-500'} flex-shrink-0"></i>
          <div class="overflow-hidden truncate">
            <div class="truncate">${escapeHtml(sess.title || 'Untitled Session')}</div>
            <div class="text-[10px] text-slate-500 font-mono">${dateStr} • <span class="${badgeColor}">${isFable ? 'Fable' : 'Opus'}</span></div>
          </div>
        </div>
        <button class="btn-del-item opacity-0 group-hover:opacity-100 p-1 hover:text-red-400 text-slate-500 rounded" title="Delete">
          <i data-lucide="trash-2" class="w-3 h-3"></i>
        </button>
      `;

      item.addEventListener('click', (e) => {
        if (e.target.closest('.btn-del-item')) return;
        closeSessionDropdown();
        switchSession(sess.session_id);
      });

      const delBtn = item.querySelector('.btn-del-item');
      if (delBtn) {
        delBtn.addEventListener('click', async (e) => {
          e.stopPropagation();
          if (confirm(`Delete conversation "${sess.title}"?`)) {
            await deleteSession(sess.session_id);
          }
        });
      }

      sessionDropdownList.appendChild(item);
    });

    if (window.lucide) window.lucide.createIcons();
  }

  function renderModalSessions(sessions, activeId, filterText = '') {
    if (!historyModalList) return;
    historyModalList.innerHTML = '';

    const filtered = sessions.filter(s => 
      !filterText || (s.title && s.title.toLowerCase().includes(filterText.toLowerCase()))
    );

    if (!filtered.length) {
      historyModalList.innerHTML = '<div class="text-slate-500 py-8 text-center text-xs">No saved conversations found.</div>';
      return;
    }

    filtered.forEach(sess => {
      const isActive = sess.session_id === activeId;
      const card = document.createElement('div');
      card.className = `p-3 rounded-xl border transition-all flex items-center justify-between ${
        isActive 
          ? 'bg-cyan-500/10 border-cyan-500/40 text-white' 
          : 'bg-dark-bg/60 border-dark-border hover:border-slate-600 text-slate-200'
      }`;

      const dateStr = sess.updated_at ? new Date(sess.updated_at * 1000).toLocaleString([], { dateStyle: 'medium', timeStyle: 'short' }) : '';
      const isFable = (sess.model_id || '').includes('fable');
      const badgeClass = isFable ? 'bg-purple-500/20 text-purple-300 border-purple-500/30' : 'bg-cyan-500/20 text-cyan-300 border-cyan-500/30';
      const modelName = isFable ? 'Claude Fable 5.0' : 'Claude Opus 5.0';

      card.innerHTML = `
        <div class="flex items-center gap-3 overflow-hidden flex-1 pr-2">
          <div class="w-8 h-8 rounded-lg ${isActive ? 'bg-cyan-500/20 text-cyan-400' : 'bg-dark-card text-slate-400'} flex items-center justify-center flex-shrink-0">
            <i data-lucide="${isActive ? 'message-circle' : 'message-square'}" class="w-4 h-4"></i>
          </div>
          <div class="overflow-hidden truncate">
            <div class="font-bold text-xs truncate text-white">${escapeHtml(sess.title || 'Untitled Session')}</div>
            <div class="text-[11px] text-slate-400 font-mono flex items-center gap-2 mt-0.5">
              <span class="px-1.5 py-0.2 rounded border text-[10px] ${badgeClass}">${modelName}</span>
              <span>•</span>
              <span>${sess.message_count || 0} messages</span>
              <span>•</span>
              <span>${dateStr}</span>
            </div>
          </div>
        </div>
        <div class="flex items-center gap-2">
          ${isActive ? '<span class="text-[11px] font-mono text-cyan-400 px-2 py-0.5 rounded bg-cyan-500/10 border border-cyan-500/20 font-medium">Active</span>' : `
            <button class="btn-load-modal px-2.5 py-1 text-xs bg-dark-card hover:bg-cyan-600 text-slate-300 hover:text-white border border-dark-border rounded-lg transition-colors flex items-center gap-1 font-medium">
              <i data-lucide="corner-down-right" class="w-3.5 h-3.5"></i>
              <span>Load Chat</span>
            </button>
          `}
          <button class="btn-delete-modal p-1.5 text-slate-500 hover:text-red-400 hover:bg-red-500/10 rounded-lg transition-colors" title="Delete Session">
            <i data-lucide="trash-2" class="w-4 h-4"></i>
          </button>
        </div>
      `;

      const loadBtn = card.querySelector('.btn-load-modal');
      if (loadBtn) {
        loadBtn.addEventListener('click', () => {
          closeHistoryModal();
          switchSession(sess.session_id);
        });
      }

      const delBtn = card.querySelector('.btn-delete-modal');
      if (delBtn) {
        delBtn.addEventListener('click', async () => {
          if (confirm(`Delete conversation "${sess.title}"?`)) {
            await deleteSession(sess.session_id);
          }
        });
      }

      historyModalList.appendChild(card);
    });

    if (window.lucide) window.lucide.createIcons();
  }

  async function startNewSession() {
    try {
      const res = await fetch('/api/sessions/new', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ title: 'New Conversation' })
      });
      const data = await res.json();
      if (data.success) {
        activeSessionId = data.session_id;
        if (sessionTitleDisplay) sessionTitleDisplay.textContent = data.title;
        if (chatMessages) {
          chatMessages.innerHTML = '';
          if (welcomeHero) {
            chatMessages.appendChild(welcomeHero);
            welcomeHero.classList.remove('hidden');
          }
        }
        if (data.repo) {
          updateRepoUI(data.repo);
          loadFilesAndTree();
        }
        await refreshAllSessionViews();
        appendSystemNotification('✨ Started a new conversation. Active codebase memory preserved.');
      }
    } catch (err) {
      alert(`Failed to create new session: ${err.message}`);
    }
  }

  async function switchSession(sessionId) {
    if (sessionId === activeSessionId) return;
    try {
      const res = await fetch('/api/sessions/switch', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ session_id: sessionId })
      });
      const data = await res.json();
      if (data.success) {
        activeSessionId = data.session_id;
        if (sessionTitleDisplay) sessionTitleDisplay.textContent = data.title;
        if (data.model_id && selectModel) selectModel.value = data.model_id;
        if (data.metrics) updateStatsUI(data.metrics);

        // Reload active codebase for switched session
        if (data.repo) {
          updateRepoUI(data.repo);
          loadFilesAndTree();
        } else if (data.repo_path && inputRepoPath) {
          inputRepoPath.value = data.repo_path;
        }

        if (data.messages && data.messages.length > 0) {
          if (welcomeHero) welcomeHero.classList.add('hidden');
          renderFullHistory(data.messages);
        } else {
          if (chatMessages && welcomeHero) {
            chatMessages.innerHTML = '';
            chatMessages.appendChild(welcomeHero);
            welcomeHero.classList.remove('hidden');
          }
        }
        await refreshAllSessionViews();
        appendSystemNotification(`📁 Switched to saved conversation: <strong>${escapeHtml(data.title)}</strong>.`);
      }
    } catch (err) {
      alert(`Failed to switch session: ${err.message}`);
    }
  }

  async function deleteSession(sessionId) {
    try {
      const res = await fetch(`/api/sessions/${sessionId}`, { method: 'DELETE' });
      const data = await res.json();
      if (data.success) {
        if (sessionId === activeSessionId) {
          await loadSessionHistory();
        }
        await refreshAllSessionViews();
      }
    } catch (err) {
      alert(`Failed to delete session: ${err.message}`);
    }
  }

  // Session Dropdown Handlers
  function toggleSessionDropdown() {
    if (sessionDropdownMenu) {
      sessionDropdownMenu.classList.toggle('hidden');
      if (!sessionDropdownMenu.classList.contains('hidden') && sessionDropdownSearch) {
        sessionDropdownSearch.focus();
        renderDropdownSessions(cachedSessions, activeSessionId, sessionDropdownSearch.value);
      }
    }
  }
  function closeSessionDropdown() {
    if (sessionDropdownMenu) sessionDropdownMenu.classList.add('hidden');
  }

  if (btnSessionDropdown) {
    btnSessionDropdown.addEventListener('click', (e) => {
      e.stopPropagation();
      toggleSessionDropdown();
    });
  }

  if (sessionDropdownSearch) {
    sessionDropdownSearch.addEventListener('input', () => {
      renderDropdownSessions(cachedSessions, activeSessionId, sessionDropdownSearch.value);
    });
    sessionDropdownSearch.addEventListener('click', e => e.stopPropagation());
  }

  if (btnDropdownNewChat) {
    btnDropdownNewChat.addEventListener('click', () => {
      closeSessionDropdown();
      startNewSession();
    });
  }

  // History Modal Handlers
  function openHistoryModal() {
    if (historyModal) {
      historyModal.classList.remove('hidden');
      if (historyModalSearch) {
        historyModalSearch.value = '';
        historyModalSearch.focus();
      }
      renderModalSessions(cachedSessions, activeSessionId);
    }
  }
  function closeHistoryModal() {
    if (historyModal) historyModal.classList.add('hidden');
  }

  if (btnOpenHistory) btnOpenHistory.addEventListener('click', openHistoryModal);
  if (btnCloseHistory) btnCloseHistory.addEventListener('click', closeHistoryModal);
  if (btnModalNewChat) {
    btnModalNewChat.addEventListener('click', () => {
      closeHistoryModal();
      startNewSession();
    });
  }

  if (historyModalSearch) {
    historyModalSearch.addEventListener('input', () => {
      renderModalSessions(cachedSessions, activeSessionId, historyModalSearch.value);
    });
  }

  // Global click to dismiss dropdowns
  document.addEventListener('click', (e) => {
    if (sessionDropdownMenu && !sessionDropdownMenu.contains(e.target) && !btnSessionDropdown.contains(e.target)) {
      closeSessionDropdown();
    }
  });

  // Hook New Chat Buttons
  if (btnNewChat) btnNewChat.addEventListener('click', startNewSession);
  if (btnSidebarNewSession) btnSidebarNewSession.addEventListener('click', startNewSession);

  // Model selection change listener
  if (selectModel) {
    selectModel.addEventListener('change', async () => {
      const selectedModelId = selectModel.value;
      try {
        const res = await fetch('/api/model', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ model_id: selectedModelId })
        });
        const data = await res.json();
        if (data.success) {
          const modelName = data.model?.name || selectedModelId;
          appendSystemNotification(`⚡ Active model switched to <strong>${modelName}</strong>.`);
          await refreshAllSessionViews();
        }
      } catch (err) {
        alert(`Failed to switch model: ${err.message}`);
      }
    });
  }

  function updateRepoUI(repo) {
    if (!repo) return;
    if (inputRepoPath) inputRepoPath.value = repo.root_path || '';
    if (repoNameDisplay) repoNameDisplay.textContent = repo.name || 'Repository';
    if (repoFileCount) repoFileCount.textContent = `${repo.total_files || 0} files`;
    if (repoLocDisplay) repoLocDisplay.textContent = `${(repo.total_lines || 0).toLocaleString()} LOC`;
    
    const kb = ((repo.total_bytes || 0) / 1024).toFixed(1);
    if (repoMemoryDisplay) repoMemoryDisplay.textContent = `${kb} KB (~${(repo.total_tokens || 0).toLocaleString()} tokens)`;

    // Language badges
    if (repoLanguagesBadges) {
      repoLanguagesBadges.innerHTML = '';
      const langs = repo.languages || {};
      Object.entries(langs).sort((a, b) => b[1] - a[1]).slice(0, 5).forEach(([ext, count]) => {
        const badge = document.createElement('span');
        badge.className = 'px-1.5 py-0.5 rounded bg-dark-border text-cyan-400 font-mono text-[10px]';
        badge.textContent = `${ext} (${count})`;
        repoLanguagesBadges.appendChild(badge);
      });
    }

    // Key Docs list
    if (keyDocsList) {
      keyDocsList.innerHTML = '';
      if (repo.key_files && repo.key_files.length > 0) {
        repo.key_files.forEach(file => {
          const item = document.createElement('div');
          item.className = 'flex items-center gap-2 p-1.5 rounded hover:bg-dark-hover cursor-pointer text-slate-300 hover:text-white transition-colors';
          item.innerHTML = `<i data-lucide="file-text" class="w-3.5 h-3.5 text-cyan-400"></i><span class="font-mono text-xs truncate">${file}</span>`;
          item.addEventListener('click', () => openCodeDrawer(file));
          keyDocsList.appendChild(item);
        });
        if (window.lucide) window.lucide.createIcons();
      }
    }
  }

  async function loadFilesAndTree() {
    try {
      const [treeRes, filesRes] = await Promise.all([
        fetch('/api/repo/tree'),
        fetch('/api/repo/files')
      ]);
      const treeData = await treeRes.json();
      const filesData = await filesRes.json();

      renderFileTree(filesData.files || []);
    } catch (e) {
      console.error('Failed to load tree:', e);
    }
  }

  function renderFileTree(files) {
    if (!fileTreeList) return;
    fileTreeList.innerHTML = '';
    if (!files.length) {
      fileTreeList.innerHTML = '<div class="text-slate-500 py-2">No files indexed.</div>';
      return;
    }

    files.forEach(f => {
      const row = document.createElement('div');
      row.className = 'flex items-center justify-between p-1 rounded hover:bg-dark-hover cursor-pointer group transition-colors';
      row.innerHTML = `
        <div class="flex items-center gap-1.5 overflow-hidden">
          <i data-lucide="file" class="w-3.5 h-3.5 text-slate-500 group-hover:text-cyan-400 flex-shrink-0"></i>
          <span class="truncate text-slate-300 group-hover:text-white">${f.rel_path}</span>
        </div>
        <span class="text-[10px] text-slate-500 font-mono">${f.line_count}L</span>
      `;
      row.addEventListener('click', () => openCodeDrawer(f.rel_path));
      fileTreeList.appendChild(row);
    });
    if (window.lucide) window.lucide.createIcons();
  }

  // Scan Repo Handler
  if (btnScanRepo) {
    btnScanRepo.addEventListener('click', async () => {
      const path = inputRepoPath ? inputRepoPath.value.trim() : '';
      if (!path) return;

      btnScanRepo.disabled = true;
      btnScanRepo.innerHTML = '<i data-lucide="loader-2" class="w-3.5 h-3.5 animate-spin"></i><span>Scanning...</span>';
      if (window.lucide) window.lucide.createIcons();

      try {
        const res = await fetch('/api/repo/scan', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ repo_path: path })
        });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || 'Scan failed');

        updateRepoUI(data);
        loadFilesAndTree();
        await refreshAllSessionViews();
        appendSystemNotification(`✓ Successfully scanned repository <strong>${data.repo_name}</strong> (${data.total_files} files, ${data.total_lines.toLocaleString()} lines of code).`);
      } catch (err) {
        alert(`Failed to scan repository: ${err.message}`);
      } finally {
        btnScanRepo.disabled = false;
        btnScanRepo.innerHTML = '<i data-lucide="refresh-cw" class="w-3.5 h-3.5"></i><span>Scan</span>';
        if (window.lucide) window.lucide.createIcons();
      }
    });
  }

  // 3-Way Tab switching in sidebar (Tree / Docs / Sessions)
  function setActiveTab(tab) {
    if (!tabBtnTree || !tabBtnDocs || !tabBtnSessions) return;
    
    [tabBtnTree, tabBtnDocs, tabBtnSessions].forEach(btn => {
      btn.className = 'flex-1 py-2 text-slate-400 hover:text-slate-200 flex items-center justify-center gap-1';
    });
    [tabContentTree, tabContentDocs, tabContentSessions].forEach(c => c && c.classList.add('hidden'));

    if (tab === 'tree') {
      tabBtnTree.className = 'flex-1 py-2 text-cyan-400 border-b-2 border-cyan-400 bg-dark-card/30 flex items-center justify-center gap-1';
      if (tabContentTree) tabContentTree.classList.remove('hidden');
    } else if (tab === 'docs') {
      tabBtnDocs.className = 'flex-1 py-2 text-cyan-400 border-b-2 border-cyan-400 bg-dark-card/30 flex items-center justify-center gap-1';
      if (tabContentDocs) tabContentDocs.classList.remove('hidden');
    } else if (tab === 'sessions') {
      tabBtnSessions.className = 'flex-1 py-2 text-cyan-400 border-b-2 border-cyan-400 bg-dark-card/30 flex items-center justify-center gap-1';
      if (tabContentSessions) tabContentSessions.classList.remove('hidden');
      refreshAllSessionViews();
    }
  }

  if (tabBtnTree) tabBtnTree.addEventListener('click', () => setActiveTab('tree'));
  if (tabBtnDocs) tabBtnDocs.addEventListener('click', () => setActiveTab('docs'));
  if (tabBtnSessions) tabBtnSessions.addEventListener('click', () => setActiveTab('sessions'));

  // Code Viewer Drawer
  async function openCodeDrawer(relPath) {
    if (!codeDrawer) return;
    try {
      const res = await fetch(`/api/repo/file?path=${encodeURIComponent(relPath)}`);
      if (!res.ok) throw new Error('Could not open file');
      const data = await res.json();

      if (codeDrawerFilename) codeDrawerFilename.textContent = data.rel_path;
      if (codeDrawerMeta) codeDrawerMeta.textContent = `${data.line_count} lines • ${(data.size_bytes / 1024).toFixed(1)} KB`;
      
      if (codeDrawerContent) {
        codeDrawerContent.textContent = data.content;
        if (window.hljs) window.hljs.highlightElement(codeDrawerContent);
      }

      codeDrawer.classList.remove('translate-x-full');
    } catch (e) {
      alert(`Error loading file: ${e.message}`);
    }
  }

  if (btnCloseDrawer && codeDrawer) {
    btnCloseDrawer.addEventListener('click', () => {
      codeDrawer.classList.add('translate-x-full');
    });
  }

  if (btnCopyCode && codeDrawerContent) {
    btnCopyCode.addEventListener('click', () => {
      navigator.clipboard.writeText(codeDrawerContent.textContent);
      btnCopyCode.innerHTML = '<i data-lucide="check" class="w-3.5 h-3.5 text-green-400"></i><span>Copied!</span>';
      if (window.lucide) window.lucide.createIcons();
      setTimeout(() => {
        btnCopyCode.innerHTML = '<i data-lucide="copy" class="w-3.5 h-3.5"></i><span>Copy</span>';
        if (window.lucide) window.lucide.createIcons();
      }, 2000);
    });
  }

  // Search Modal Handlers
  function openSearchModal() {
    if (searchModal && searchModalInput) {
      searchModal.classList.remove('hidden');
      searchModalInput.focus();
    }
  }
  function closeSearchModal() {
    if (searchModal) searchModal.classList.add('hidden');
  }

  if (btnOpenSearch) btnOpenSearch.addEventListener('click', openSearchModal);
  if (btnCloseSearch) btnCloseSearch.addEventListener('click', closeSearchModal);

  document.addEventListener('keydown', (e) => {
    if ((e.metaKey || e.ctrlKey) && e.key === 'k') {
      e.preventDefault();
      openSearchModal();
    }
    if (e.key === 'Escape') {
      closeSearchModal();
      closeHistoryModal();
      closeSessionDropdown();
      closeJetskiModal();
      if (statsModal) statsModal.classList.add('hidden');
      if (codeDrawer) codeDrawer.classList.add('translate-x-full');
    }
  });


  let searchTimeout = null;
  if (searchModalInput && searchResultsList) {
    searchModalInput.addEventListener('input', () => {
      clearTimeout(searchTimeout);
      const query = searchModalInput.value.trim();
      if (!query) {
        searchResultsList.innerHTML = '<div class="text-slate-500 text-center py-8">Type a search query above to search the scanned codebase.</div>';
        return;
      }

      searchTimeout = setTimeout(async () => {
        searchResultsList.innerHTML = '<div class="text-slate-400 text-center py-4">Searching...</div>';
        try {
          const res = await fetch('/api/repo/search', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ query: query })
          });
          const data = await res.json();
          renderSearchResults(data.result);
        } catch (err) {
          searchResultsList.innerHTML = `<div class="text-red-400 py-2">${err.message}</div>`;
        }
      }, 300);
    });
  }

  function renderSearchResults(resultText) {
    if (!searchResultsList) return;
    if (!resultText || resultText.startsWith('No matches')) {
      searchResultsList.innerHTML = `<div class="text-slate-500 text-center py-8">${resultText}</div>`;
      return;
    }

    searchResultsList.innerHTML = '';
    const lines = resultText.split('\n').filter(l => l.includes(':'));
    lines.forEach(l => {
      const parts = l.split(':');
      if (parts.length >= 3) {
        const file = parts[0];
        const lineNo = parts[1];
        const snippet = parts.slice(2).join(':');

        const card = document.createElement('div');
        card.className = 'p-2 rounded bg-dark-bg border border-dark-border hover:border-cyan-500/40 cursor-pointer group transition-all';
        card.innerHTML = `
          <div class="flex items-center justify-between text-cyan-400 font-semibold mb-1">
            <span>${file}</span>
            <span class="text-slate-500 text-[10px]">Line ${lineNo}</span>
          </div>
          <div class="text-slate-300 font-mono text-[11px] truncate">${snippet}</div>
        `;
        card.addEventListener('click', () => {
          closeSearchModal();
          openCodeDrawer(file);
        });
        searchResultsList.appendChild(card);
      }
    });
  }

  // Stats Modal
  if (btnStats && statsModal) {
    btnStats.addEventListener('click', () => {
      statsModal.classList.remove('hidden');
    });
  }
  if (btnCloseStats && statsModal) {
    btnCloseStats.addEventListener('click', () => {
      statsModal.classList.add('hidden');
    });
  }

  function updateStatsUI(metrics) {
    if (!metrics) return;
    if (statsInputTokens) statsInputTokens.textContent = (metrics.input_tokens || 0).toLocaleString();
    if (statsOutputTokens) statsOutputTokens.textContent = (metrics.output_tokens || 0).toLocaleString();
    if (statsToolCalls) statsToolCalls.textContent = (metrics.tool_calls || 0).toLocaleString();
    if (statsTurns) statsTurns.textContent = (metrics.message_count || 0).toLocaleString();
  }

  // Clear Chat Handler
  if (btnClear) {
    btnClear.addEventListener('click', async () => {
      if (!confirm('Clear conversation history for this session? Repository context will remain in memory.')) return;
      await fetch('/api/chat/clear', { method: 'POST' });
      if (chatMessages && welcomeHero) {
        chatMessages.innerHTML = '';
        chatMessages.appendChild(welcomeHero);
        welcomeHero.classList.remove('hidden');
      }
      await refreshAllSessionViews();
    });
  }

  // Code Review Button
  if (btnReview) {
    btnReview.addEventListener('click', () => {
      triggerReviewStream();
    });
  }

  // Quick Prompt Delegation (handles cards & chips dynamically)
  document.addEventListener('click', (e) => {
    const target = e.target.closest('.quick-prompt-card, .chip-prompt');
    if (target) {
      const prompt = target.getAttribute('data-prompt');
      if (prompt) {
        if (chatInput) chatInput.value = prompt;
        sendMessage(prompt);
      }
    }
  });

  // Chat Submission Form
  if (chatForm) {
    chatForm.addEventListener('submit', (e) => {
      e.preventDefault();
      const msg = chatInput ? chatInput.value.trim() : '';
      if (!msg || isGenerating) return;
      sendMessage(msg);
    });
  }

  // Input Keyboard Handling (Enter to submit, Shift+Enter for newline)
  if (chatInput) {
    chatInput.addEventListener('keydown', (e) => {
      if (e.key === 'Enter' && !e.shiftKey) {
        e.preventDefault();
        if (chatForm) {
          chatForm.dispatchEvent(new Event('submit'));
        }
      }
    });
  }

  async function sendMessage(messageText) {
    if (!messageText || isGenerating) return;
    if (welcomeHero) welcomeHero.classList.add('hidden');

    // Auto-update session title if first message
    if (sessionTitleDisplay && (sessionTitleDisplay.textContent === 'New Conversation' || sessionTitleDisplay.textContent === 'Session')) {
      const newTitle = messageText.length > 30 ? messageText.substring(0, 30) + '...' : messageText;
      sessionTitleDisplay.textContent = newTitle;
    }

    // Render User Message
    appendUserMessage(messageText);
    if (chatInput) {
      chatInput.value = '';
      chatInput.style.height = 'auto';
    }

    // Start Assistant Response Card
    const assistantCard = createAssistantCard();
    if (chatMessages) {
      chatMessages.appendChild(assistantCard);
      scrollToBottom();
    }

    setGeneratingState(true);

    try {
      const res = await fetch('/api/chat/stream', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ message: messageText })
      });

      await handleSSEStream(res, assistantCard);
    } catch (err) {
      renderStreamError(assistantCard, err.message);
    } finally {
      setGeneratingState(false);
      await fetchStatus();
      await refreshAllSessionViews();
    }
  }

  async function triggerReviewStream() {
    if (isGenerating) return;
    if (welcomeHero) welcomeHero.classList.add('hidden');

    if (sessionTitleDisplay && (sessionTitleDisplay.textContent === 'New Conversation' || sessionTitleDisplay.textContent === 'Session')) {
      sessionTitleDisplay.textContent = 'Code Review Assessment';
    }

    appendUserMessage('⚡ Run Code Review & Architectural Assessment');

    const assistantCard = createAssistantCard();
    if (chatMessages) {
      chatMessages.appendChild(assistantCard);
      scrollToBottom();
    }

    setGeneratingState(true);

    try {
      const res = await fetch('/api/chat/review', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' }
      });

      await handleSSEStream(res, assistantCard);
    } catch (err) {
      renderStreamError(assistantCard, err.message);
    } finally {
      setGeneratingState(false);
      await fetchStatus();
      await refreshAllSessionViews();
    }
  }

  async function handleSSEStream(response, assistantCard) {
    if (!response.body) {
      throw new Error('ReadableStream not supported by browser/response.');
    }
    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let accumulatedText = '';
    let hasError = false;
    const textContainer = assistantCard.querySelector('.response-text-container');
    const toolsContainer = assistantCard.querySelector('.response-tools-container');

    while (true) {
      const { value, done } = await reader.read();
      if (done) break;

      const chunk = decoder.decode(value, { stream: true });
      const lines = chunk.split('\n');

      for (const line of lines) {
        if (line.startsWith('data: ')) {
          try {
            const data = JSON.parse(line.substring(6));

            if (data.type === 'text_delta') {
              accumulatedText += data.delta;
              if (textContainer) {
                textContainer.innerHTML = window.marked ? window.marked.parse(accumulatedText) : accumulatedText;
                textContainer.classList.add('streaming-cursor');
                addCopyButtons(textContainer);
              }
              scrollToBottom();
            } else if (data.type === 'tool_start') {
              if (toolsContainer) renderToolStart(toolsContainer, data.name, data.input);
              scrollToBottom();
            } else if (data.type === 'tool_end') {
              if (toolsContainer) renderToolEnd(toolsContainer, data.name, data.output);
              scrollToBottom();
            } else if (data.type === 'done') {
              if (textContainer) textContainer.classList.remove('streaming-cursor');
              if (data.metrics) updateStatsUI(data.metrics);
            } else if (data.type === 'error') {
              hasError = true;
              renderStreamError(assistantCard, data.error);
            }
          } catch (e) {
            // Ignore partial SSE parsing frames
          }
        }
      }
    }

    if (textContainer) {
      textContainer.classList.remove('streaming-cursor');
      if (!hasError && !accumulatedText.trim() && (!toolsContainer || !toolsContainer.children.length)) {
        textContainer.innerHTML = '<span class="text-slate-400 text-xs italic">Response completed.</span>';
      }
    }
    if (window.lucide) window.lucide.createIcons();
  }

  function appendUserMessage(text) {
    if (!chatMessages) return;
    const card = document.createElement('div');
    card.className = 'flex justify-end gap-3';
    card.innerHTML = `
      <div class="user-message-bubble max-w-2xl bg-gradient-to-tr from-cyan-600/20 to-blue-600/20 border border-cyan-500/30 rounded-2xl rounded-tr-sm px-4 py-3 text-sm text-slate-100 shadow-md">
        <p class="whitespace-pre-wrap">${escapeHtml(text)}</p>
      </div>
    `;
    chatMessages.appendChild(card);
    scrollToBottom();
  }

  function createAssistantCard(initialText = '') {
    const card = document.createElement('div');
    card.className = 'assistant-message-card flex gap-3.5 max-w-4xl group';
    const activeModelName = selectModel?.options[selectModel.selectedIndex]?.text.split('(')[0].trim() || 'Claude';
    const isFable = activeModelName.toLowerCase().includes('fable');
    const badgeClass = isFable ? 'text-purple-400' : 'text-cyan-400';
    const avatarGrad = isFable ? 'from-purple-600 to-indigo-500 shadow-purple-500/20' : 'from-cyan-600 to-indigo-500 shadow-cyan-500/20';

    card.innerHTML = `
      <div class="w-8 h-8 rounded-lg bg-gradient-to-tr ${avatarGrad} flex items-center justify-center flex-shrink-0 shadow-md mt-1">
        <i data-lucide="bot" class="w-4 h-4 text-white"></i>
      </div>
      <div class="flex-1 space-y-2 overflow-hidden">
        <div class="flex items-center justify-between">
          <div class="flex items-center gap-2">
            <span class="font-bold text-xs text-white">${escapeHtml(activeModelName)}</span>
            <span class="text-[10px] ${badgeClass} font-mono">Pair Programmer</span>
          </div>
          <!-- Copy Full Response Action Button -->
          <button class="btn-copy-response opacity-70 hover:opacity-100 px-2 py-1 text-[11px] font-mono text-slate-400 hover:text-cyan-400 rounded-md hover:bg-cyan-500/10 border border-transparent hover:border-cyan-500/20 flex items-center gap-1 transition-all" title="Copy response as Markdown">
            <i data-lucide="copy" class="w-3.5 h-3.5"></i>
            <span>Copy Response</span>
          </button>
        </div>
        <div class="response-tools-container space-y-1.5"></div>
        <div class="assistant-message-bubble response-text-container markdown-body bg-dark-card/60 border border-dark-border rounded-2xl rounded-tl-sm p-4 text-sm shadow-md">
          <span class="text-slate-400 text-xs animate-pulse">Thinking and analyzing codebase...</span>
        </div>
      </div>
    `;

    // Hook Copy Response Button
    const copyRespBtn = card.querySelector('.btn-copy-response');
    if (copyRespBtn) {
      copyRespBtn.addEventListener('click', () => {
        const textContainer = card.querySelector('.response-text-container');
        if (!textContainer) return;
        const textToCopy = textContainer.innerText || textContainer.textContent || '';
        navigator.clipboard.writeText(textToCopy);
        copyRespBtn.innerHTML = '<i data-lucide="check" class="w-3.5 h-3.5 text-green-400"></i><span class="text-green-400 font-semibold">Copied!</span>';
        if (window.lucide) window.lucide.createIcons({ root: copyRespBtn });
        setTimeout(() => {
          copyRespBtn.innerHTML = '<i data-lucide="copy" class="w-3.5 h-3.5"></i><span>Copy Response</span>';
          if (window.lucide) window.lucide.createIcons({ root: copyRespBtn });
        }, 2000);
      });
    }

    if (window.lucide) window.lucide.createIcons({ root: card });
    return card;
  }

  function renderToolStart(container, toolName, inputObj) {
    const el = document.createElement('div');
    el.id = `tool-${toolName}-${Date.now()}`;
    el.className = 'tool-call-card bg-dark-card border border-dark-border rounded-lg p-2 text-xs font-mono space-y-1';
    el.innerHTML = `
      <div class="flex items-center justify-between text-yellow-400">
        <span class="flex items-center gap-1.5">
          <i data-lucide="settings" class="w-3.5 h-3.5 animate-spin"></i>
          <span>Executing tool: <strong>${toolName}</strong></span>
        </span>
        <span class="text-[10px] text-slate-500">running</span>
      </div>
      <div class="text-[11px] text-slate-400 truncate">${escapeHtml(JSON.stringify(inputObj))}</div>
    `;
    container.appendChild(el);
    if (window.lucide) window.lucide.createIcons({ root: el });
  }

  function renderToolEnd(container, toolName, output) {
    const lastTool = container.lastElementChild;
    if (lastTool) {
      const preview = output.length > 200 ? output.substring(0, 200) + '...' : output;
      lastTool.innerHTML = `
        <div class="flex items-center justify-between text-emerald-400">
          <span class="flex items-center gap-1.5">
            <i data-lucide="check-circle" class="w-3.5 h-3.5"></i>
            <span>Tool executed: <strong>${toolName}</strong></span>
          </span>
          <span class="text-[10px] text-slate-500">done</span>
        </div>
        <div class="text-[11px] text-slate-300 bg-dark-bg/60 p-1.5 rounded border border-dark-border/40 font-mono whitespace-pre-wrap max-h-24 overflow-y-auto custom-scrollbar">${escapeHtml(preview)}</div>
      `;
      if (window.lucide) window.lucide.createIcons({ root: lastTool });
    }
  }

  function renderStreamError(card, errMsg) {
    const textContainer = card.querySelector('.response-text-container');
    if (!textContainer) return;
    textContainer.innerHTML = `
      <div class="p-3 rounded-lg bg-red-500/10 border border-red-500/30 text-red-300 text-xs space-y-1">
        <div class="font-bold flex items-center gap-1"><i data-lucide="alert-triangle" class="w-4 h-4"></i> Error communicating with Claude</div>
        <p class="font-mono">${escapeHtml(errMsg)}</p>
      </div>
    `;
    if (window.lucide) window.lucide.createIcons({ root: textContainer });
  }

  function appendSystemNotification(htmlContent) {
    if (!chatMessages) return;
    const el = document.createElement('div');
    el.className = 'text-center my-3 text-xs text-slate-400 bg-dark-card/40 border border-dark-border rounded-full py-1 px-4 max-w-fit mx-auto';
    el.innerHTML = htmlContent;
    chatMessages.appendChild(el);
    scrollToBottom();
  }

  function addCopyButtons(container) {
    container.querySelectorAll('pre').forEach(pre => {
      if (pre.querySelector('.copy-code-btn')) return;
      const btn = document.createElement('button');
      btn.className = 'copy-code-btn px-2 py-1 bg-dark-card hover:bg-dark-hover border border-dark-border text-slate-300 rounded text-[11px] font-mono flex items-center gap-1 shadow-sm';
      btn.innerHTML = '<i data-lucide="copy" class="w-3 h-3"></i><span>Copy Code</span>';
      btn.addEventListener('click', () => {
        const code = pre.querySelector('code')?.innerText || '';
        navigator.clipboard.writeText(code);
        btn.innerHTML = '<i data-lucide="check" class="w-3 h-3 text-green-400"></i><span>Copied</span>';
        setTimeout(() => {
          btn.innerHTML = '<i data-lucide="copy" class="w-3 h-3"></i><span>Copy Code</span>';
          if (window.lucide) window.lucide.createIcons({ root: btn });
        }, 2000);
      });
      pre.appendChild(btn);
      if (window.lucide) window.lucide.createIcons({ root: btn });
    });
  }

  function setGeneratingState(generating) {
    isGenerating = generating;
    if (btnSend) {
      btnSend.disabled = generating;
      if (generating) {
        btnSend.innerHTML = '<i data-lucide="loader-2" class="w-3.5 h-3.5 animate-spin"></i>';
      } else {
        btnSend.innerHTML = '<span>Send</span><i data-lucide="arrow-up" class="w-3.5 h-3.5"></i>';
      }
      if (window.lucide) window.lucide.createIcons({ root: btnSend });
    }
  }

  // =========================================================================
  // Jetski / Antigravity Multi-Agent Orchestration UI Logic
  // =========================================================================
  const btnJetskiSettings = document.getElementById('btn-jetski-settings');
  const jetskiStatusDot = document.getElementById('jetski-status-dot');
  const jetskiModal = document.getElementById('jetski-modal');
  const btnCloseJetski = document.getElementById('btn-close-jetski');
  const jetskiModalStatusBadge = document.getElementById('jetski-modal-status-badge');
  const jetskiMismatchBanner = document.getElementById('jetski-mismatch-banner');
  const jetskiMismatchTag = document.getElementById('jetski-mismatch-tag');

  const jetskiSummarySource = document.getElementById('jetski-summary-source');
  const jetskiSummaryAddress = document.getElementById('jetski-summary-address');
  const jetskiSummaryPid = document.getElementById('jetski-summary-pid');
  const jetskiSummaryToken = document.getElementById('jetski-summary-token');

  const btnJetskiRediscover = document.getElementById('btn-jetski-rediscover');
  const jetskiPortsTbody = document.getElementById('jetski-ports-tbody');

  const btnJetskiTestConn = document.getElementById('btn-jetski-test-conn');
  const jetskiTestVerdict = document.getElementById('jetski-test-verdict');

  const btnToggleManualOverride = document.getElementById('btn-toggle-manual-override');
  const manualOverrideForm = document.getElementById('manual-override-form');
  const manualOverrideIcon = document.getElementById('manual-override-icon');
  const jetskiCfgAutodiscover = document.getElementById('jetski-cfg-autodiscover');
  const jetskiCfgAddress = document.getElementById('jetski-cfg-address');
  const jetskiCfgToken = document.getElementById('jetski-cfg-token');
  const jetskiCfgConv = document.getElementById('jetski-cfg-conv');
  const btnJetskiClearCfg = document.getElementById('btn-jetski-clear-cfg');
  const btnJetskiSaveCfg = document.getElementById('btn-jetski-save-cfg');

  const jetskiConversationsList = document.getElementById('jetski-conversations-list');

  function openJetskiModal() {
    if (jetskiModal) {
      jetskiModal.classList.remove('hidden');
      fetchJetskiStatus();
      loadJetskiConversations();
    }
  }

  function closeJetskiModal() {
    if (jetskiModal) {
      jetskiModal.classList.add('hidden');
    }
  }

  if (btnJetskiSettings) btnJetskiSettings.addEventListener('click', openJetskiModal);
  if (btnCloseJetski) btnCloseJetski.addEventListener('click', closeJetskiModal);

  // Toggle manual overrides accordion
  if (btnToggleManualOverride && manualOverrideForm) {
    btnToggleManualOverride.addEventListener('click', () => {
      manualOverrideForm.classList.toggle('hidden');
      if (manualOverrideIcon) {
        manualOverrideIcon.classList.toggle('rotate-180');
      }
    });
  }

  async function fetchJetskiStatus() {
    try {
      const res = await fetch('/api/jetski/status');
      if (!res.ok) return;
      const data = await res.json();
      updateJetskiUI(data);
    } catch (e) {
      console.error('Failed to fetch Jetski status:', e);
      if (jetskiStatusDot) jetskiStatusDot.className = 'w-2 h-2 rounded-full bg-red-500';
    }
  }

  function updateJetskiUI(data) {
    if (!data || !data.resolved) return;
    const resolved = data.resolved;
    const cfg = data.config || {};

    const hasAddr = Boolean(resolved.address);
    const hasToken = Boolean(resolved.is_token_set);
    const wsMatch = Boolean(resolved.workspace_match);
    const source = resolved.source || 'none';

    // 1. Update Header Dot & Modal Badge
    if (jetskiStatusDot) {
      if (hasAddr && hasToken && (wsMatch || source === 'manual' || source === 'env')) {
        jetskiStatusDot.className = 'w-2 h-2 rounded-full bg-emerald-400 animate-pulse';
        jetskiStatusDot.title = `Jetski Connected (${resolved.address})`;
      } else if (hasAddr && !wsMatch) {
        jetskiStatusDot.className = 'w-2 h-2 rounded-full bg-amber-400';
        jetskiStatusDot.title = `Jetski Connected to Mismatched Workspace (${resolved.address})`;
      } else if (hasAddr) {
        jetskiStatusDot.className = 'w-2 h-2 rounded-full bg-amber-400';
        jetskiStatusDot.title = `Jetski Language Server Reachable (${resolved.address})`;
      } else {
        jetskiStatusDot.className = 'w-2 h-2 rounded-full bg-red-500';
        jetskiStatusDot.title = 'No Working Jetski Language Server';
      }
    }

    if (jetskiModalStatusBadge) {
      if (hasAddr && hasToken && wsMatch) {
        jetskiModalStatusBadge.className = 'text-[10px] px-2 py-0.5 rounded-full font-mono font-medium bg-emerald-500/20 text-emerald-300 border border-emerald-500/30';
        jetskiModalStatusBadge.textContent = `🟢 Connected (${resolved.address})`;
      } else if (hasAddr && !wsMatch) {
        jetskiModalStatusBadge.className = 'text-[10px] px-2 py-0.5 rounded-full font-mono font-medium bg-amber-500/20 text-amber-300 border border-amber-500/30';
        jetskiModalStatusBadge.textContent = `🟡 Workspace Mismatch (${resolved.address})`;
      } else if (hasAddr) {
        jetskiModalStatusBadge.className = 'text-[10px] px-2 py-0.5 rounded-full font-mono font-medium bg-amber-500/20 text-amber-300 border border-amber-500/30';
        jetskiModalStatusBadge.textContent = `🟡 Port Reachable (${resolved.address})`;
      } else {
        jetskiModalStatusBadge.className = 'text-[10px] px-2 py-0.5 rounded-full font-mono font-medium bg-red-500/20 text-red-300 border border-red-500/30';
        jetskiModalStatusBadge.textContent = '❌ Disconnected';
      }
    }

    // 2. Mismatch Banner
    if (jetskiMismatchBanner) {
      if (hasAddr && !wsMatch && source === 'auto') {
        jetskiMismatchBanner.classList.remove('hidden');
        if (jetskiMismatchTag) jetskiMismatchTag.textContent = resolved.workspace || 'unknown';
      } else {
        jetskiMismatchBanner.classList.add('hidden');
      }
    }

    // 3. Connection Summary Grid
    if (jetskiSummarySource) {
      const sourceLabels = {
        'env': '⚡ ENV Var',
        'manual': '🛠️ Manual',
        'auto': '🤖 Auto',
        'none': '❌ None'
      };
      jetskiSummarySource.textContent = sourceLabels[source] || source;
    }
    if (jetskiSummaryAddress) {
      jetskiSummaryAddress.textContent = resolved.address || '(not resolved)';
    }
    if (jetskiSummaryPid) {
      jetskiSummaryPid.textContent = resolved.pid ? `PID ${resolved.pid}` : '(none)';
    }
    if (jetskiSummaryToken) {
      jetskiSummaryToken.textContent = hasToken ? '●●●●●● (Set)' : 'Missing';
      jetskiSummaryToken.className = hasToken ? 'font-bold text-emerald-400' : 'font-bold text-red-400';
    }

    // 4. Fill Manual Config Inputs
    if (jetskiCfgAutodiscover) {
      jetskiCfgAutodiscover.checked = (cfg.auto_discover !== false);
    }
    if (jetskiCfgAddress && !jetskiCfgAddress.value) {
      jetskiCfgAddress.value = cfg.address || '';
    }
    if (jetskiCfgConv && !jetskiCfgConv.value) {
      jetskiCfgConv.value = cfg.conversation_id || '';
    }

    // 5. Render Probed Ports Table
    if (resolved.probed_ports && resolved.probed_ports.length > 0) {
      renderPortsTable(resolved.probed_ports, resolved.pid, wsMatch);
    }
  }

  function renderPortsTable(ports, pid, defaultWsMatch) {
    if (!jetskiPortsTbody) return;
    jetskiPortsTbody.innerHTML = '';

    if (!ports || ports.length === 0) {
      jetskiPortsTbody.innerHTML = '<tr><td colspan="5" class="p-4 text-center text-slate-500 font-sans">No candidate ports discovered.</td></tr>';
      return;
    }

    ports.forEach(p => {
      const tr = document.createElement('tr');
      tr.className = 'hover:bg-dark-hover/40 transition-colors';

      const isWorking = Boolean(p.is_working);
      const statusIcon = isWorking ? '🟢' : (p.status === 'invalid_token' ? '🟡' : '⚪');
      const statusClass = isWorking ? 'text-emerald-400 font-bold' : (p.status === 'invalid_token' ? 'text-amber-400' : 'text-slate-400');
      const wsMatchText = (p.workspace_match !== undefined ? p.workspace_match : defaultWsMatch) ? '✅ Match' : '⚠️ Other';

      tr.innerHTML = `
        <td class="p-2 pl-3 font-semibold text-cyan-300">${escapeHtml(p.address || `localhost:${p.port}`)}</td>
        <td class="p-2 text-slate-400">${p.pid || pid || '--'}</td>
        <td class="p-2 text-slate-300 text-[10px]">${wsMatchText}</td>
        <td class="p-2 ${statusClass}">${statusIcon} ${escapeHtml(p.status || 'unknown')}</td>
        <td class="p-2 pr-3 text-slate-400 truncate max-w-xs" title="${escapeHtml(p.classification || '')}">${escapeHtml(p.classification || '--')}</td>
      `;
      jetskiPortsTbody.appendChild(tr);
    });
  }

  // Re-discover Button Handler
  if (btnJetskiRediscover) {
    btnJetskiRediscover.addEventListener('click', async () => {
      btnJetskiRediscover.disabled = true;
      btnJetskiRediscover.innerHTML = '<i data-lucide="loader-2" class="w-3 h-3 animate-spin"></i><span>Scanning...</span>';
      if (window.lucide) window.lucide.createIcons({ root: btnJetskiRediscover });

      try {
        const res = await fetch('/api/jetski/discover', { method: 'POST' });
        const data = await res.json();
        if (data.probed_ports) {
          renderPortsTable(data.probed_ports, data.recommended?.pid, data.recommended?.workspace_match);
        }
        await fetchJetskiStatus();
      } catch (err) {
        alert(`Auto-discovery error: ${err.message}`);
      } finally {
        btnJetskiRediscover.disabled = false;
        btnJetskiRediscover.innerHTML = '<i data-lucide="refresh-cw" class="w-3 h-3"></i><span>Re-discover</span>';
        if (window.lucide) window.lucide.createIcons({ root: btnJetskiRediscover });
      }
    });
  }

  // Test Connection Button Handler
  if (btnJetskiTestConn) {
    btnJetskiTestConn.addEventListener('click', async () => {
      btnJetskiTestConn.disabled = true;
      btnJetskiTestConn.innerHTML = '<i data-lucide="loader-2" class="w-3 h-3 animate-spin"></i><span>Probing...</span>';
      if (window.lucide) window.lucide.createIcons({ root: btnJetskiTestConn });

      if (jetskiTestVerdict) {
        jetskiTestVerdict.innerHTML = '<span class="text-slate-400 animate-pulse">Sending authentication probe to language server...</span>';
      }

      try {
        const manualAddr = jetskiCfgAddress ? jetskiCfgAddress.value.trim() : '';
        const manualToken = jetskiCfgToken ? jetskiCfgToken.value.trim() : '';

        const payload = {};
        if (manualAddr) payload.address = manualAddr;
        if (manualToken) payload.token = manualToken;

        const res = await fetch('/api/jetski/test', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(payload)
        });
        const data = await res.json();

        if (jetskiTestVerdict) {
          const isSuccess = data.success;
          const bgClass = isSuccess ? 'bg-emerald-500/10 border-emerald-500/30 text-emerald-300' : 'bg-red-500/10 border-red-500/30 text-red-300';
          jetskiTestVerdict.className = `p-2.5 rounded-lg border text-[11px] font-mono space-y-1 ${bgClass}`;
          jetskiTestVerdict.innerHTML = `
            <div class="font-bold flex items-center gap-1.5">
              <span>${escapeHtml(data.verdict || 'Result received')}</span>
            </div>
            <div class="text-[10px] opacity-80">Target: ${escapeHtml(data.address || 'none')} • Status: ${escapeHtml(data.status || 'unknown')}</div>
          `;
        }
        await fetchJetskiStatus();
      } catch (err) {
        if (jetskiTestVerdict) {
          jetskiTestVerdict.className = 'p-2.5 rounded-lg border bg-red-500/10 border-red-500/30 text-red-300 text-[11px] font-mono';
          jetskiTestVerdict.textContent = `Test connection failed: ${err.message}`;
        }
      } finally {
        btnJetskiTestConn.disabled = false;
        btnJetskiTestConn.innerHTML = '<i data-lucide="play" class="w-3 h-3"></i><span>Test Connection</span>';
        if (window.lucide) window.lucide.createIcons({ root: btnJetskiTestConn });
      }
    });
  }

  // Save Configuration Handler
  if (btnJetskiSaveCfg) {
    btnJetskiSaveCfg.addEventListener('click', async () => {
      const address = jetskiCfgAddress ? jetskiCfgAddress.value.trim() : '';
      const token = jetskiCfgToken ? jetskiCfgToken.value.trim() : '';
      const convId = jetskiCfgConv ? jetskiCfgConv.value.trim() : '';
      const autoDiscover = jetskiCfgAutodiscover ? jetskiCfgAutodiscover.checked : true;

      btnJetskiSaveCfg.disabled = true;
      try {
        const res = await fetch('/api/jetski/config', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            address: address || null,
            token: token || null,
            conversation_id: convId || null,
            auto_discover: autoDiscover
          })
        });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || 'Save failed');

        if (jetskiCfgToken) jetskiCfgToken.value = ''; // clear sensitive token from input view
        await fetchJetskiStatus();
        alert('Jetski configuration saved to ~/.claude_coding_agent/jetski_config.json (permissions: 0600).');
      } catch (err) {
        alert(`Failed to save configuration: ${err.message}`);
      } finally {
        btnJetskiSaveCfg.disabled = false;
      }
    });
  }

  // Clear Configuration Handler
  if (btnJetskiClearCfg) {
    btnJetskiClearCfg.addEventListener('click', async () => {
      if (!confirm('Clear all manual Jetski overrides and restore default auto-discovery?')) return;
      try {
        const res = await fetch('/api/jetski/config', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            address: '',
            token: '',
            conversation_id: '',
            auto_discover: true
          })
        });
        if (jetskiCfgAddress) jetskiCfgAddress.value = '';
        if (jetskiCfgToken) jetskiCfgToken.value = '';
        if (jetskiCfgConv) jetskiCfgConv.value = '';
        if (jetskiCfgAutodiscover) jetskiCfgAutodiscover.checked = true;

        await fetchJetskiStatus();
        alert('Manual overrides cleared. Auto-discovery restored.');
      } catch (err) {
        alert(`Failed to clear overrides: ${err.message}`);
      }
    });
  }

  // Load Recent Conversations Handler
  async function loadJetskiConversations() {
    if (!jetskiConversationsList) return;
    try {
      const res = await fetch('/api/jetski/conversations?limit=10');
      if (!res.ok) return;
      const data = await res.json();
      const convs = data.conversations || [];

      jetskiConversationsList.innerHTML = '';
      if (!convs.length) {
        jetskiConversationsList.innerHTML = '<div class="text-slate-500 p-3 text-center text-xs">No active conversation history found in state.vscdb.</div>';
        return;
      }

      convs.forEach((c, idx) => {
        const row = document.createElement('div');
        row.className = 'p-2 rounded-lg bg-dark-card/50 border border-dark-border hover:border-slate-600 flex items-center justify-between transition-colors text-xs font-mono';
        
        const isLive = Boolean(c.is_live);
        const liveBadge = isLive 
          ? '<span class="px-1.5 py-0.2 rounded bg-emerald-500/20 text-emerald-300 text-[10px] font-bold border border-emerald-500/30">🟢 LIVE</span>' 
          : '<span class="text-slate-500 text-[10px]">Dormant</span>';

        row.innerHTML = `
          <div class="flex items-center gap-2 overflow-hidden flex-1 pr-2">
            ${liveBadge}
            <span class="text-slate-200 truncate font-semibold">${escapeHtml(c.id)}</span>
            <span class="text-[10px] text-slate-500 font-sans">• ${escapeHtml(c.last_finished_iso || '')}</span>
          </div>
          <button class="btn-use-relay px-2 py-0.5 rounded bg-dark-sidebar hover:bg-cyan-600 text-slate-300 hover:text-white border border-dark-border text-[10px] font-sans transition-colors" title="Copy or set as relay UUID">
            Select
          </button>
        `;

        const btnUse = row.querySelector('.btn-use-relay');
        if (btnUse) {
          btnUse.addEventListener('click', () => {
            if (jetskiCfgConv) jetskiCfgConv.value = c.id;
            navigator.clipboard.writeText(c.id);
            btnUse.textContent = 'Selected!';
            setTimeout(() => { btnUse.textContent = 'Select'; }, 1500);
          });
        }

        jetskiConversationsList.appendChild(row);
      });
    } catch (e) {
      console.error('Failed to load Jetski conversations:', e);
    }
  }

  function scrollToBottom() {

    if (chatMessages) {
      chatMessages.scrollTop = chatMessages.scrollHeight;
    }
  }

  function escapeHtml(str) {
    return (str || '')
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#039;');
  }
});
