import { Component } from "react";

// Catches render errors in its children and shows a readable message.
export default class ErrorBoundary extends Component {
  constructor(props) {
    super(props);
    this.state = { error: null };
  }

  static getDerivedStateFromError(error) {
    return { error };
  }

  componentDidCatch(error, info) {
    console.error("UI render error", error, info);
  }

  render() {
    if (this.state.error) {
      const title = this.props.title || "Something went wrong";
      const detail = String(this.state.error?.message || this.state.error || "Unknown error");
      return (
        <div className="error-boundary" role="alert">
          <h2>{title}</h2>
          <p>This part of the page hit an error and stopped.</p>
          <pre>{detail}</pre>
          <button type="button" className="primary" onClick={() => window.location.reload()}>
            Reload page
          </button>
        </div>
      );
    }
    return this.props.children;
  }
}
