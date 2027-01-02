export interface WebSocketClientOptions {
  reconnectInterval: number;
  maxReconnectInterval: number;
  maxReconnectAttempts: number;
}

export type WebSocketUrlProvider = string | (() => string | null | undefined);

export default class WebSocketClient {
  public url: WebSocketUrlProvider;
  public options: WebSocketClientOptions;
  public reconnectAttempts: number;
  public handlers: Map<string, ((data?: any) => void)[]> = new Map();
  public ws: WebSocket | null = null;
  private shouldReconnect: boolean = true;
  private reconnectTimer: ReturnType<typeof setTimeout> | null = null;

  constructor(url: WebSocketUrlProvider, options: Partial<WebSocketClientOptions> = {}) {
    this.url = url;
    this.options = {
      reconnectInterval: 1000,
      maxReconnectInterval: 30000,
      maxReconnectAttempts: 10,
      ...options,
    };
    this.reconnectAttempts = 0;
    this.connect();
    // Heartbeats
    this.on('ping', () => this.send('pong', null));
  }

  private _clearReconnectTimer() {
    if (this.reconnectTimer !== null) {
      clearTimeout(this.reconnectTimer);
      this.reconnectTimer = null;
    }
  }

  private _resolveUrl(): string | null {
    const resolved = typeof this.url === 'function' ? this.url() : this.url;
    return resolved || null;
  }

  public connect() {
    this._clearReconnectTimer();
    this.shouldReconnect = true;

    const targetUrl = this._resolveUrl();
    if (!targetUrl) {
      this.emit('disconnect', { code: 0, reason: 'Missing WebSocket URL' });
      return;
    }

    if (this.ws) {
      this.ws.onopen = null;
      this.ws.onclose = null;
      this.ws.onmessage = null;
      this.ws.onerror = null;
      if (this.ws.readyState === WebSocket.OPEN || this.ws.readyState === WebSocket.CONNECTING) {
        this.ws.close();
      }
    }

    this.ws = new WebSocket(targetUrl);
    this._setupEventHandlers();
  }

  public disconnect() {
    this.shouldReconnect = false;
    this._clearReconnectTimer();
    if (this.ws) {
      const socket = this.ws;
      this.ws = null;
      socket.onopen = null;
      socket.onclose = null;
      socket.onmessage = null;
      socket.onerror = null;
      socket.close();
    }
  }

  private _setupEventHandlers() {
    if (!this.ws) {
      return;
    }
    const socket = this.ws;
    socket.onopen = () => {
      if (this.ws !== socket) {
        return;
      }
      this.reconnectAttempts = 0;
      this.emit('connect');
    };

    socket.onclose = (event) => {
      if (this.ws !== socket) {
        return;
      }
      this.ws = null;
      this.emit('disconnect', { code: event.code, reason: event.reason });
      if (this.shouldReconnect) {
        this.reconnect();
      }
    };

    socket.onmessage = (event) => {
      if (this.ws !== socket) {
        return;
      }
      try {
        const message = JSON.parse(event.data);
        this.emit(message.type, message.data);
      } catch {
        // ignore malformed frames
      }
    };

    socket.onerror = (error) => {
      if (this.ws !== socket) {
        return;
      }
      this.emit('error', error);
    };
  }

  public destroy() {
    this.shouldReconnect = false;
    this.disconnect();
    this.handlers.clear();
  }

  public reconnect() {
    if (!this.shouldReconnect) {
      return;
    }
    if (this.reconnectAttempts < this.options.maxReconnectAttempts) {
      this.reconnectAttempts++;
      const delay = Math.min(
        this.options.reconnectInterval * 2 ** (this.reconnectAttempts - 1),
        this.options.maxReconnectInterval,
      );
      this._clearReconnectTimer();
      this.reconnectTimer = setTimeout(() => {
        this.reconnectTimer = null;
        if (this.shouldReconnect) {
          this.connect();
        }
      }, delay);
    } else {
      this.emit('reconnect_failed');
    }
  }

  public on(event: string, handler: (data?: any) => void) {
    if (!this.handlers.has(event)) {
      this.handlers.set(event, []);
    }

    this.handlers.get(event)!.push(handler);
  }

  public off(event: string, handler: (data?: any) => void) {
    if (this.handlers.has(event)) {
      this.handlers.set(
        event,
        this.handlers.get(event)!.filter((h) => h !== handler),
      );
    }
  }

  public emit(event: string, data: any = null) {
    if (this.handlers.has(event)) {
      this.handlers.get(event)!.forEach((handler) => handler(data));
    }
  }

  public send(type: string, data: any) {
    if (!this.ws) {
      return;
    }

    if (this.ws.readyState === WebSocket.OPEN) {
      this.ws.send(JSON.stringify({ type, data }));
    }
  }
}
