const MODEL_STORAGE_KEY = 'privacy_chat_model';
const DEFAULT_MODEL = { id: 'openai/gpt-3.5-turbo', name: 'GPT-3.5 Turbo' };

document.addEventListener('DOMContentLoaded', () => {
    const chatContainer = document.getElementById('chatContainer');
    const messageInput = document.getElementById('messageInput');
    const sendButton = document.getElementById('sendButton');
    const sensitiveTermsArea = document.getElementById('sensitiveTerms');
    const saveTermsBtn = document.getElementById('saveTermsBtn');
    const saveTermsStatus = document.getElementById('saveTermsStatus');
    const activeModelName = document.getElementById('activeModelName');
    const chatHistoryList = document.getElementById('chatHistoryList');
    const newChatBtn = document.getElementById('newChatBtn');

    // ── Session Management ──────────────────────────────────────────────────
    let sessionId = localStorage.getItem('privacy_chat_session');

    async function loadChatHistoryList() {
        try {
            const res = await fetch('/api/chats');
            if (res.ok) {
                const data = await res.json();
                renderChatHistoryList(data.chats);
                
                // Determine which session to load
                if (!sessionId && data.chats.length > 0) {
                    loadChat(data.chats[0].session_id);
                } else if (!sessionId) {
                    startNewChat();
                } else {
                    loadChat(sessionId);
                }
            }
        } catch (e) {
            console.error("Failed to load chat history list:", e);
            if (!sessionId) startNewChat();
        }
    }

    function renderChatHistoryList(chats) {
        if (!chatHistoryList) return;
        chatHistoryList.innerHTML = '';
        chats.forEach(chat => {
            const item = document.createElement('div');
            item.className = 'chat-history-item';
            if (chat.session_id === sessionId) item.classList.add('active');
            
            const titleSpan = document.createElement('span');
            titleSpan.className = 'title';
            titleSpan.textContent = chat.title;
            titleSpan.title = chat.title;
            
            const deleteBtn = document.createElement('button');
            deleteBtn.className = 'delete-chat-btn';
            deleteBtn.innerHTML = '&times;';
            deleteBtn.title = 'Delete chat';
            deleteBtn.addEventListener('click', async (e) => {
                e.stopPropagation(); // prevent triggering the loadChat click
                if (confirm('Are you sure you want to delete this chat?')) {
                    try {
                        const res = await fetch(`/api/chats/${chat.session_id}`, { method: 'DELETE' });
                        if (res.ok) {
                            if (chat.session_id === sessionId) {
                                sessionId = null;
                                localStorage.removeItem('privacy_chat_session');
                                chatContainer.innerHTML = '';
                            }
                            loadChatHistoryList();
                        }
                    } catch (err) {
                        console.error("Failed to delete chat:", err);
                    }
                }
            });

            item.appendChild(titleSpan);
            item.appendChild(deleteBtn);

            item.addEventListener('click', () => loadChat(chat.session_id));
            chatHistoryList.appendChild(item);
        });
    }

    async function loadChat(id) {
        sessionId = id;
        localStorage.setItem('privacy_chat_session', sessionId);
        
        // Update UI active state
        if (chatHistoryList) {
            Array.from(chatHistoryList.children).forEach(el => {
                el.classList.toggle('active', el.textContent === id || el.title === id);
            });
        }

        // Clear container
        chatContainer.innerHTML = '';

        try {
            const res = await fetch(`/api/chats/${id}`);
            if (res.ok) {
                const data = await res.json();
                if (data.messages && data.messages.length > 0) {
                    data.messages.forEach(msg => {
                        const debugInfo = msg.sanitized_message ? {
                            sanitized_message: msg.sanitized_message,
                            assistant_reply_sanitized: msg.assistant_reply_sanitized || ""
                        } : null;
                        appendMessage(msg.role, msg.content, debugInfo, false);
                    });
                } else {
                    appendGreeting();
                }
            } else {
                appendGreeting();
            }
        } catch (e) {
            console.error("Failed to load chat:", e);
            appendGreeting();
        }
    }

    function appendGreeting() {
        appendMessage('assistant', "Hello! I'm a privacy-preserving AI assistant. Any sensitive data you send will be anonymized before being sent to the cloud. What can I help you with today?");
    }

    function startNewChat() {
        sessionId = crypto.randomUUID();
        localStorage.setItem('privacy_chat_session', sessionId);
        chatContainer.innerHTML = '';
        appendGreeting();
        if (chatHistoryList) {
            Array.from(chatHistoryList.children).forEach(el => el.classList.remove('active'));
        }
    }

    if (newChatBtn) {
        newChatBtn.addEventListener('click', startNewChat);
    }

    // ── Active model ────────────────────────────────────────────────────────
    function getActiveModel() {
        try {
            const saved = localStorage.getItem(MODEL_STORAGE_KEY);
            return saved ? JSON.parse(saved) : DEFAULT_MODEL;
        } catch (e) {
            return DEFAULT_MODEL;
        }
    }

    function updateModelDisplay() {
        const m = getActiveModel();
        if (activeModelName) activeModelName.textContent = m.name || m.id;
    }

    updateModelDisplay();

    // ── Sensitive terms persistence ─────────────────────────────────────────
    async function loadTerms() {
        try {
            const res = await fetch('/api/terms');
            if (res.ok) {
                const data = await res.json();
                if (data.terms) {
                    sensitiveTermsArea.value = data.terms;
                }
            }
        } catch (e) {
            console.error("Failed to load terms:", e);
        }
    }

    async function saveTerms() {
        if (!sensitiveTermsArea) return;
        const terms = sensitiveTermsArea.value;
        saveTermsBtn.textContent = 'Saving...';
        
        try {
            const res = await fetch('/api/terms', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ terms })
            });
            if (res.ok) {
                saveTermsStatus.style.display = 'block';
                setTimeout(() => { saveTermsStatus.style.display = 'none'; }, 2000);
            }
        } catch (e) {
            console.error("Failed to save terms:", e);
        } finally {
            saveTermsBtn.textContent = 'Save to Disk';
        }
    }

    if (saveTermsBtn) saveTermsBtn.addEventListener('click', saveTerms);
    
    // Auto-load terms on startup
    loadTerms();

    // ── Typing indicator ────────────────────────────────────────────────────
    function createTypingIndicator() {
        const el = document.createElement('div');
        el.className = 'typing-indicator';
        el.innerHTML = '<span></span><span></span><span></span>';
        return el;
    }

    // ── Append a message bubble ─────────────────────────────────────────────
    function appendMessage(role, content, debugInfo = null, isTyping = false) {
        const messageDiv = document.createElement('div');
        messageDiv.className = `message ${role}`;

        const avatarDiv = document.createElement('div');
        avatarDiv.className = 'avatar';
        avatarDiv.textContent = role === 'user' ? 'U' : 'AI';

        const bubbleContainer = document.createElement('div');
        bubbleContainer.className = 'bubble-container';

        const bubbleDiv = document.createElement('div');
        bubbleDiv.className = 'message-bubble';

        if (isTyping) {
            bubbleDiv.appendChild(createTypingIndicator());
            messageDiv.id = 'loadingMessage';
        } else {
            if (typeof marked !== 'undefined' && typeof DOMPurify !== 'undefined') {
                bubbleDiv.innerHTML = DOMPurify.sanitize(marked.parse(content));
            } else {
                bubbleDiv.textContent = content;
                bubbleDiv.style.whiteSpace = 'pre-wrap';
            }
        }

        bubbleContainer.appendChild(bubbleDiv);

        if (debugInfo) {
            const debugDiv = document.createElement('div');
            debugDiv.className = 'debug-info';
            debugDiv.textContent =
                `Sanitized to LLM:\n${debugInfo.sanitized_message}\n\n` +
                `Raw LLM response:\n${debugInfo.assistant_reply_sanitized}`;
            bubbleContainer.appendChild(debugDiv);
        }

        messageDiv.appendChild(avatarDiv);
        messageDiv.appendChild(bubbleContainer);
        chatContainer.appendChild(messageDiv);

        chatContainer.scrollTo({ top: chatContainer.scrollHeight, behavior: 'smooth' });
    }

    function removeTypingIndicator() {
        const el = document.getElementById('loadingMessage');
        if (el) el.remove();
    }

    // ── Send message ────────────────────────────────────────────────────────
    async function sendMessage() {
        const message = messageInput.value.trim();
        if (!message) return;

        const sensitiveTerms = sensitiveTermsArea ? sensitiveTermsArea.value : '';
        const model = getActiveModel();

        messageInput.value = '';
        messageInput.style.height = 'auto'; // Reset height
        sendButton.disabled = true;

        appendMessage('user', message);
        appendMessage('assistant', '', null, true);   // typing indicator

        try {
            const response = await fetch('/chat', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    session_id: sessionId,
                    message: message,
                    sensitive_terms: sensitiveTerms,
                    model: model.id
                })
            });

            removeTypingIndicator();
            const data = await response.json();

            if (data.error) {
                appendMessage('assistant', `Error: ${data.error}`);
            } else {
                appendMessage('assistant', data.assistant_reply_rehydrated, {
                    sanitized_message: data.sanitized_message,
                    assistant_reply_sanitized: data.assistant_reply_sanitized
                });
                
                // Refresh chat list to update the timestamp sorting
                fetch('/api/chats')
                    .then(r => r.json())
                    .then(d => renderChatHistoryList(d.chats))
                    .catch(e => console.error(e));
            }
        } catch (error) {
            removeTypingIndicator();
            appendMessage('assistant', `Network Error: ${error.message}`);
        } finally {
            sendButton.disabled = false;
            messageInput.focus();
        }
    }

    sendButton.addEventListener('click', sendMessage);
    
    // Handle Enter to send, Shift+Enter for newline
    messageInput.addEventListener('keydown', (e) => {
        if (e.key === 'Enter' && !e.shiftKey) {
            e.preventDefault();
            sendMessage();
        }
    });

    // Auto-resize the textarea
    messageInput.addEventListener('input', function() {
        this.style.height = 'auto';
        this.style.height = (this.scrollHeight) + 'px';
    });

    // Initial load
    loadChatHistoryList();
});
