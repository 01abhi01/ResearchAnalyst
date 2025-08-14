import asyncio
import aiohttp
import json
import os
import tkinter as tk
from tkinter import scrolledtext, messagebox, filedialog
import threading
from typing import List, Dict, Any
from pydantic import BaseModel, Field
from dotenv import load_dotenv
from datetime import datetime

# Load environment variables
load_dotenv()

class WebSearchItem(BaseModel):
    query: str = Field(description="The search term to use for web search")
    reason: str = Field(description="Why this search is important for the query")

class WebSearchPlan(BaseModel):
    searches: List[WebSearchItem] = Field(description="List of web searches to perform")

class SearchResult(BaseModel):
    query: str
    summary: str
    sources: List[str] = []

class ResearchReport(BaseModel):
    title: str
    summary: str
    detailed_report: str
    sources: List[str]
    follow_up_questions: List[str]

class DeepResearcher:
    def __init__(self):
        self.claude_api_key = os.getenv('CLAUDE_API_KEY')
        if not self.claude_api_key:
            raise ValueError("CLAUDE_API_KEY not found in environment variables")
        
        self.serpapi_key = os.getenv('SERPAPI_KEY')  # You'll need this for web search
        if not self.serpapi_key:
            print("Warning: SERPAPI_KEY not found. Using mock search results.")
        
        self.claude_url = "https://api.anthropic.com/v1/messages"
        self.headers = {
            "x-api-key": self.claude_api_key,
            "anthropic-version": "2023-06-01",
            "content-type": "application/json"
        }

    async def call_claude(self, prompt: str, system_prompt: str = None, max_tokens: int = 4000) -> str:
        """Call Claude API with the given prompt"""
        messages = [{"role": "user", "content": prompt}]
        
        payload = {
            "model": "claude-3-5-sonnet-20241022",
            "max_tokens": max_tokens,
            "messages": messages
        }
        
        if system_prompt:
            payload["system"] = system_prompt
        
        async with aiohttp.ClientSession() as session:
            async with session.post(self.claude_url, headers=self.headers, json=payload) as response:
                if response.status == 200:
                    result = await response.json()
                    return result['content'][0]['text']
                else:
                    error_text = await response.text()
                    raise Exception(f"Claude API error: {response.status} - {error_text}")

    async def plan_searches(self, query: str) -> WebSearchPlan:
        """Create a plan for web searches based on the query"""
        print(f"🧠 Planning searches for: {query}")
        
        system_prompt = """You are a research planning assistant. Given a query, create a structured plan of web searches to comprehensively research the topic."""
        
        prompt = f"""
        Query: {query}
        
        Create a plan of 3-5 specific web searches that would comprehensively research this topic. 
        For each search, provide:
        1. The exact search query to use
        2. The reason why this search is important
        
        Return your response as a JSON object with this structure:
        {{
            "searches": [
                {{
                    "query": "search term",
                    "reason": "why this search is important"
                }}
            ]
        }}
        """
        
        response = await self.call_claude(prompt, system_prompt)
        
        # Parse JSON response
        try:
            json_start = response.find('{')
            json_end = response.rfind('}') + 1
            json_str = response[json_start:json_end]
            plan_data = json.loads(json_str)
            return WebSearchPlan(**plan_data)
        except Exception as e:
            print(f"Error parsing search plan: {e}")
            # Fallback plan
            return WebSearchPlan(searches=[
                WebSearchItem(query=query, reason="Primary search for the main topic"),
                WebSearchItem(query=f"{query} latest developments", reason="Find recent updates"),
                WebSearchItem(query=f"{query} analysis comparison", reason="Get analytical perspectives")
            ])

    async def web_search(self, query: str) -> Dict[str, Any]:
        """Perform web search using SerpAPI (or mock results if no API key)"""
        if not self.serpapi_key:
            # Mock search results for demonstration
            return {
                "query": query,
                "results": [
                    f"Mock result 1 for '{query}': This is a simulated search result with relevant information about the topic.",
                    f"Mock result 2 for '{query}': Additional context and details about the subject matter.",
                    f"Mock result 3 for '{query}': Further insights and analysis on this topic."
                ],
                "sources": [
                    f"https://example.com/article1-{query.replace(' ', '-')}",
                    f"https://example.com/article2-{query.replace(' ', '-')}",
                    f"https://example.com/article3-{query.replace(' ', '-')}"
                ]
            }
        
        # Real SerpAPI implementation
        serpapi_url = "https://serpapi.com/search"
        params = {
            "q": query,
            "api_key": self.serpapi_key,
            "engine": "google",
            "num": 10
        }
        
        async with aiohttp.ClientSession() as session:
            async with session.get(serpapi_url, params=params) as response:
                if response.status == 200:
                    data = await response.json()
                    results = []
                    sources = []
                    
                    for result in data.get('organic_results', [])[:5]:
                        results.append(f"{result.get('title', '')}: {result.get('snippet', '')}")
                        sources.append(result.get('link', ''))
                    
                    return {
                        "query": query,
                        "results": results,
                        "sources": sources
                    }
                else:
                    print(f"Search API error for '{query}': {response.status}")
                    return {"query": query, "results": [], "sources": []}

    async def search_and_summarize(self, item: WebSearchItem) -> SearchResult:
        """Perform web search and create summary using Claude"""
        print(f"🔍 Searching: {item.query}")
        
        # Get search results
        search_data = await self.web_search(item.query)
        
        # Summarize with Claude
        system_prompt = """You are a research assistant. Summarize web search results into 2-3 concise paragraphs, focusing on key facts and insights."""
        
        prompt = f"""
        Search Query: {item.query}
        Reason for Search: {item.reason}
        
        Search Results:
        {chr(10).join(search_data['results'])}
        
        Create a concise 2-3 paragraph summary of these search results. Focus on:
        - Key facts and insights
        - Recent developments
        - Important trends or patterns
        - Actionable information
        
        Write clearly and factually, avoiding fluff.
        """
        
        summary = await self.call_claude(prompt, system_prompt)
        
        return SearchResult(
            query=item.query,
            summary=summary.strip(),
            sources=search_data['sources']
        )

    async def perform_searches(self, search_plan: WebSearchPlan) -> List[SearchResult]:
        """Execute all searches concurrently"""
        print(f"🚀 Executing {len(search_plan.searches)} searches concurrently...")
        
        tasks = [self.search_and_summarize(item) for item in search_plan.searches]
        results = await asyncio.gather(*tasks, return_exceptions=True)
        
        # Filter out exceptions
        valid_results = [r for r in results if isinstance(r, SearchResult)]
        
        print(f"✅ Completed {len(valid_results)} searches")
        return valid_results

    async def write_comprehensive_report(self, query: str, search_results: List[SearchResult]) -> ResearchReport:
        """Create comprehensive research report using Claude"""
        print("📝 Writing comprehensive report...")
        
        system_prompt = """You are a senior researcher writing comprehensive reports. Create detailed, well-structured reports with clear sections, actionable insights, and thorough analysis. 

IMPORTANT: Return ONLY the detailed report content in markdown format. Do NOT include JSON structure or formatting. Write the report as clean, readable markdown that can be directly displayed to users."""
        
        # Prepare search summaries
        search_summaries = []
        all_sources = []
        
        for result in search_results:
            search_summaries.append(f"Query: {result.query}\nFindings: {result.summary}\n")
            all_sources.extend(result.sources)
        
        prompt = f"""
        Original Research Query: {query}
        
        Research Findings:
        {chr(10).join(search_summaries)}
        
        Create a comprehensive research report with the following structure:
        
        # {query} - Research Report
        
        ## Executive Summary
        (2-3 sentences summarizing key findings)
        
        ## Detailed Analysis
        (5-8 paragraphs covering key findings with clear subheadings)
        
        ## Key Insights and Trends
        (Bullet points or numbered list of main insights)
        
        ## Implications and Recommendations
        (Actionable recommendations based on findings)
        
        ## Conclusion
        (2-3 sentences wrapping up the analysis)
        
        ## Follow-up Research Questions
        (3-5 questions for deeper investigation)
        
        Write in clear, engaging prose. Use proper markdown formatting with headers, bullet points, and emphasis where appropriate. Make it readable and informative for a general audience.
        """
        
        response = await self.call_claude(prompt, system_prompt, max_tokens=6000)
        
        # Since we're now getting markdown directly, we'll parse it differently
        lines = response.strip().split('\n')
        title = f'Research Report: {query}'
        summary = ""
        detailed_report = response.strip()
        follow_up_questions = []
        
        # Try to extract follow-up questions if they exist
        follow_up_section = False
        current_questions = []
        
        for line in lines:
            if "follow-up" in line.lower() and ("question" in line.lower() or "research" in line.lower()):
                follow_up_section = True
                continue
            elif follow_up_section and line.strip().startswith(('-', '*', '1.', '2.', '3.', '4.', '5.')):
                question = line.strip().lstrip('-*123456789. ')
                if question:
                    current_questions.append(question)
            elif follow_up_section and line.strip().startswith('#'):
                break
        
        # Extract executive summary if possible
        exec_summary_start = -1
        exec_summary_end = -1
        for i, line in enumerate(lines):
            if "executive summary" in line.lower():
                exec_summary_start = i + 1
            elif exec_summary_start > -1 and line.strip().startswith('#') and "executive summary" not in line.lower():
                exec_summary_end = i
                break
        
        if exec_summary_start > -1:
            end_idx = exec_summary_end if exec_summary_end > -1 else min(exec_summary_start + 5, len(lines))
            summary_lines = []
            for i in range(exec_summary_start, end_idx):
                if i < len(lines) and lines[i].strip() and not lines[i].strip().startswith('#'):
                    summary_lines.append(lines[i].strip())
            summary = ' '.join(summary_lines)[:500]  # Limit summary length
        
        if not summary:
            # Fallback: use first paragraph as summary
            for line in lines:
                if line.strip() and not line.strip().startswith('#') and len(line.strip()) > 50:
                    summary = line.strip()[:200] + "..."
                    break
        
        return ResearchReport(
            title=title,
            summary=summary,
            detailed_report=detailed_report,
            sources=list(set(all_sources)),  # Remove duplicates
            follow_up_questions=current_questions
        )

    async def research(self, query: str) -> ResearchReport:
        """Main research function - orchestrates the entire process"""
        start_time = datetime.now()
        print(f"🔬 Starting deep research on: '{query}'")
        
        try:
            # Step 1: Plan searches
            search_plan = await self.plan_searches(query)
            
            # Step 2: Execute searches
            search_results = await self.perform_searches(search_plan)
            
            # Step 3: Write comprehensive report
            report = await self.write_comprehensive_report(query, search_results)
            
            duration = datetime.now() - start_time
            print(f"✨ Research completed in {duration.total_seconds():.1f} seconds")
            
            return report
            
        except Exception as e:
            print(f"❌ Research failed: {e}")
            raise

# GUI Chat Interface
class GUIChatInterface:
    def __init__(self):
        self.researcher = DeepResearcher()
        self.conversation_history = []
        self.is_researching = False
        
        # Create the main window
        self.root = tk.Tk()
        self.root.title("Deep Research Assistant - AI Powered Research Tool | Created by Abhishek Rath")
        self.root.geometry("900x700")
        self.root.configure(bg='#2c3e50')
        
        # Style configuration
        self.bg_color = '#2c3e50'
        self.text_color = '#ecf0f1'
        self.accent_color = '#3498db'
        self.button_color = '#e74c3c'
        
        self.setup_gui()
        
    def setup_gui(self):
        """Set up the GUI components"""
        # Title
        title_label = tk.Label(
            self.root, 
            text="🤖 Deep Research Assistant", 
            font=("Arial", 18, "bold"),
            bg=self.bg_color,
            fg=self.accent_color
        )
        title_label.pack(pady=10)
        
        # Subtitle
        subtitle_label = tk.Label(
            self.root, 
            text="AI-Powered Comprehensive Research Tool", 
            font=("Arial", 10),
            bg=self.bg_color,
            fg=self.text_color
        )
        subtitle_label.pack(pady=(0, 10))
        
        # Chat display area
        chat_frame = tk.Frame(self.root, bg=self.bg_color)
        chat_frame.pack(fill=tk.BOTH, expand=True, padx=20, pady=10)
        
        self.chat_display = scrolledtext.ScrolledText(
            chat_frame,
            wrap=tk.WORD,
            font=("Consolas", 11),
            bg='#34495e',
            fg=self.text_color,
            insertbackground=self.text_color,
            selectbackground=self.accent_color,
            state=tk.DISABLED
        )
        self.chat_display.pack(fill=tk.BOTH, expand=True)
        
        # Input frame
        input_frame = tk.Frame(self.root, bg=self.bg_color)
        input_frame.pack(fill=tk.X, padx=20, pady=10)
        
        # Research query input
        self.query_entry = tk.Entry(
            input_frame,
            font=("Arial", 12),
            bg='#34495e',
            fg=self.text_color,
            insertbackground=self.text_color,
            relief=tk.FLAT,
            bd=5
        )
        self.query_entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 10))
        self.query_entry.bind('<Return>', self.on_enter_pressed)
        
        # Research button
        self.research_button = tk.Button(
            input_frame,
            text="🔍 Research",
            font=("Arial", 12, "bold"),
            bg=self.button_color,
            fg='white',
            relief=tk.FLAT,
            bd=0,
            padx=20,
            command=self.start_research
        )
        self.research_button.pack(side=tk.RIGHT)
        
        # Button frame
        button_frame = tk.Frame(self.root, bg=self.bg_color)
        button_frame.pack(fill=tk.X, padx=20, pady=(0, 10))
        
        # Save button
        self.save_button = tk.Button(
            button_frame,
            text="💾 Save Report",
            font=("Arial", 10),
            bg='#27ae60',
            fg='white',
            relief=tk.FLAT,
            bd=0,
            padx=15,
            command=self.save_report,
            state=tk.DISABLED
        )
        self.save_button.pack(side=tk.LEFT, padx=(0, 10))
        
        # Clear button
        clear_button = tk.Button(
            button_frame,
            text="🗑️ Clear Chat",
            font=("Arial", 10),
            bg='#95a5a6',
            fg='white',
            relief=tk.FLAT,
            bd=0,
            padx=15,
            command=self.clear_chat
        )
        clear_button.pack(side=tk.LEFT)
        
        # Status label
        self.status_label = tk.Label(
            button_frame,
            text="Ready to research...",
            font=("Arial", 10),
            bg=self.bg_color,
            fg=self.text_color
        )
        self.status_label.pack(side=tk.RIGHT)
        
        # Welcome message
        self.append_to_chat("🤖 Welcome to Deep Research Assistant!\n")
        self.append_to_chat("Created by Abhishek Rath | AI-Powered Research Tool\n\n")
        self.append_to_chat("Ask me anything and I'll research it comprehensively using AI.\n")
        self.append_to_chat("Type your research question below and click 'Research' or press Enter.\n")
        self.append_to_chat("-" * 60 + "\n\n")
        
        # Focus on input
        self.query_entry.focus()
        
    def append_to_chat(self, message, tag=None):
        """Append message to chat display with error handling"""
        try:
            if not self.root.winfo_exists():
                return  # Window has been destroyed
                
            self.chat_display.config(state=tk.NORMAL)
            self.chat_display.insert(tk.END, message)
            if tag:
                # You can add text tags here for formatting
                pass
            self.chat_display.config(state=tk.DISABLED)
            self.chat_display.see(tk.END)
            self.root.update()
        except Exception as e:
            print(f"Error appending to chat: {e}")
        
    def on_enter_pressed(self, event):
        """Handle Enter key press"""
        if not self.is_researching:
            self.start_research()
            
    def start_research(self):
        """Start research in a separate thread"""
        query = self.query_entry.get().strip()
        
        if not query:
            messagebox.showwarning("No Query", "Please enter a research question.")
            return
            
        if self.is_researching:
            messagebox.showinfo("Research in Progress", "Please wait for the current research to complete.")
            return
            
        # Clear input and disable button
        self.query_entry.delete(0, tk.END)
        self.research_button.config(state=tk.DISABLED, text="🔄 Researching...")
        self.status_label.config(text="Research in progress...")
        
        # Start research in background thread
        self.is_researching = True
        research_thread = threading.Thread(target=self.run_research, args=(query,))
        research_thread.daemon = True
        research_thread.start()
        
    def run_research(self, query):
        """Run research in background thread"""
        try:
            # Create new event loop for this thread
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            
            # Display query safely
            def display_query():
                try:
                    self.append_to_chat(f"🔍 Research Query: {query}\n")
                    self.append_to_chat("=" * 60 + "\n\n")
                except Exception as e:
                    print(f"Error displaying query: {e}")
            
            self.root.after(0, display_query)
            
            # Perform research
            report = loop.run_until_complete(self.researcher.research(query))
            
            # Display results safely
            def display_results():
                try:
                    self.display_research_report(report)
                    # Save to conversation history
                    self.conversation_history.append({
                        'query': query,
                        'report': report,
                        'timestamp': datetime.now()
                    })
                    # Enable save button after successful display
                    self.save_button.config(state=tk.NORMAL)
                except Exception as e:
                    print(f"Error displaying results: {e}")
                    self.append_to_chat(f"❌ Error displaying results: {str(e)}\n")
                    # Still enable save button even if display failed, as long as we have the report
                    self.save_button.config(state=tk.NORMAL)
            
            self.root.after(0, display_results)
            
        except Exception as e:
            print(f"Research error: {e}")
            def display_error():
                try:
                    error_msg = f"❌ Research failed: {str(e)}\n\n"
                    error_msg += "This might be due to:\n"
                    error_msg += "- Invalid API key\n"
                    error_msg += "- Network connection issues\n"
                    error_msg += "- API rate limits\n\n"
                    error_msg += "Please check your API key and try again.\n"
                    self.append_to_chat(error_msg)
                except Exception as display_error:
                    print(f"Error displaying error: {display_error}")
            
            self.root.after(0, display_error)
            
        finally:
            # Re-enable controls safely
            def complete_research():
                try:
                    self.research_completed()
                except Exception as e:
                    print(f"Error completing research: {e}")
            
            self.root.after(0, complete_research)
            
            # Clean up the event loop
            try:
                loop.close()
            except:
                pass
            
    def research_completed(self):
        """Called when research is completed"""
        try:
            if not self.root.winfo_exists():
                return  # Window has been destroyed
                
            self.is_researching = False
            self.research_button.config(state=tk.NORMAL, text="🔍 Research")
            
            # Always enable save button if we have conversation history
            if self.conversation_history:
                self.save_button.config(state=tk.NORMAL)
                print("Save button enabled - research completed successfully")
            else:
                print("Warning: No conversation history found, save button not enabled")
                
            self.status_label.config(text="Research completed!")
            self.query_entry.focus()
        except Exception as e:
            print(f"Error in research_completed: {e}")
            # Try to enable save button anyway
            try:
                if self.conversation_history:
                    self.save_button.config(state=tk.NORMAL)
            except:
                pass
        
    def display_research_report(self, report):
        """Display research report in the chat with error handling"""
        try:
            if not report:
                self.append_to_chat("❌ No report generated\n")
                return
                
            self.append_to_chat(f"📊 {report.title.upper()}\n")
            self.append_to_chat("=" * 60 + "\n\n")
            
            if hasattr(report, 'summary') and report.summary and report.summary != "Summary generation failed":
                self.append_to_chat("📋 EXECUTIVE SUMMARY:\n")
                self.append_to_chat(f"{report.summary}\n\n")
                self.append_to_chat("-" * 40 + "\n\n")
            
            self.append_to_chat("📖 FULL REPORT:\n\n")
            
            # Clean up and format the detailed report
            report_content = getattr(report, 'detailed_report', 'No detailed report available')
            
            # Remove any JSON artifacts
            if report_content.startswith('{') and report_content.endswith('}'):
                try:
                    json_data = json.loads(report_content)
                    report_content = json_data.get('detailed_report', report_content)
                except:
                    pass
            
            self.append_to_chat(report_content)
            self.append_to_chat("\n\n")
            
            if hasattr(report, 'follow_up_questions') and report.follow_up_questions:
                self.append_to_chat("-" * 40 + "\n")
                self.append_to_chat("❓ SUGGESTED FOLLOW-UP RESEARCH:\n")
                for i, question in enumerate(report.follow_up_questions, 1):
                    self.append_to_chat(f"   {i}. {question}\n")
                self.append_to_chat("\n")
            
            if hasattr(report, 'sources') and report.sources:
                self.append_to_chat("-" * 40 + "\n")
                self.append_to_chat(f"📚 SOURCES ({len(report.sources)} found):\n")
                for i, source in enumerate(report.sources[:10], 1):
                    self.append_to_chat(f"   {i}. {source}\n")
            
            self.append_to_chat("\n" + "=" * 60 + "\n\n")
            
        except Exception as e:
            error_msg = f"❌ Error displaying report: {str(e)}\n"
            error_msg += "The research was completed but there was an issue displaying the results.\n"
            self.append_to_chat(error_msg)
            print(f"Display error: {e}")
        
    def save_report(self):
        """Save the last report to file"""
        try:
            if not self.conversation_history:
                messagebox.showwarning("No Report", "No research report to save.")
                return
                
            # Get the last report
            last_entry = self.conversation_history[-1]
            report = last_entry['report']
            query = last_entry['query']
            
            # Generate filename
            default_filename = f"research_report_{datetime.now().strftime('%Y%m%d_%H%M%S')}.md"
            
            # Ask user for filename with proper parameters
            filename = filedialog.asksaveasfilename(
                title="Save Research Report",
                defaultextension=".md",
                filetypes=[("Markdown files", "*.md"), ("Text files", "*.txt"), ("All files", "*.*")],
                initialfile=default_filename
            )
            
            if filename:
                try:
                    with open(filename, 'w', encoding='utf-8') as f:
                        f.write(f"# {report.title}\n\n")
                        f.write(f"**Generated:** {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n\n")
                        f.write(f"## Query\n{query}\n\n")
                        
                        if hasattr(report, 'summary') and report.summary and report.summary != "Summary generation failed":
                            f.write(f"## Executive Summary\n{report.summary}\n\n")
                        
                        if hasattr(report, 'detailed_report') and report.detailed_report:
                            f.write(f"## Detailed Report\n{report.detailed_report}\n\n")
                        
                        if hasattr(report, 'follow_up_questions') and report.follow_up_questions:
                            f.write("## Follow-up Questions\n")
                            for q in report.follow_up_questions:
                                f.write(f"- {q}\n")
                            f.write("\n")
                        
                        if hasattr(report, 'sources') and report.sources:
                            f.write("## Sources\n")
                            for source in report.sources:
                                f.write(f"- {source}\n")
                    
                    messagebox.showinfo("Report Saved", f"Report saved successfully to:\n{filename}")
                    
                except Exception as e:
                    messagebox.showerror("Save Error", f"Failed to save report:\n{str(e)}")
                    
        except Exception as e:
            messagebox.showerror("Error", f"An error occurred while saving:\n{str(e)}")
            print(f"Save report error: {e}")
                
    def clear_chat(self):
        """Clear the chat display"""
        self.chat_display.config(state=tk.NORMAL)
        self.chat_display.delete(1.0, tk.END)
        self.chat_display.config(state=tk.DISABLED)
        
        # Add welcome message back
        self.append_to_chat("🤖 Chat cleared! Ready for new research.\n")
        self.append_to_chat("Deep Research Assistant by Abhishek Rath\n")
        self.append_to_chat("-" * 60 + "\n\n")
        
    def run(self):
        """Start the GUI"""
        try:
            self.root.mainloop()
        except KeyboardInterrupt:
            self.root.quit()

# Chat Interface
class ChatInterface:
    def __init__(self):
        self.researcher = DeepResearcher()
        self.conversation_history = []

    def display_report(self, report: ResearchReport):
        """Display the research report in a clean, human-readable format"""
        print("\n" + "="*80)
        print(f"📊 {report.title.upper()}")
        print("="*80)
        
        if report.summary and report.summary != "Summary generation failed":
            print(f"\n📋 EXECUTIVE SUMMARY:")
            print(f"{report.summary}\n")
            print("-"*60)
        
        print(f"\n📖 FULL REPORT:\n")
        
        # Clean up and format the detailed report
        report_content = report.detailed_report
        
        # Remove any JSON artifacts that might have slipped through
        if report_content.startswith('{') and report_content.endswith('}'):
            # If it's still JSON format, extract the detailed_report field
            try:
                import json
                json_data = json.loads(report_content)
                report_content = json_data.get('detailed_report', report_content)
            except:
                pass  # If parsing fails, use the content as-is
        
        # Print the formatted content
        lines = report_content.split('\n')
        for line in lines:
            if line.strip():
                # Add some spacing for headers
                if line.strip().startswith('#'):
                    print()  # Extra line before headers
                print(line)
            else:
                print()  # Preserve empty lines
        
        if report.follow_up_questions:
            print(f"\n" + "-"*60)
            print(f"❓ SUGGESTED FOLLOW-UP RESEARCH:")
            for i, question in enumerate(report.follow_up_questions, 1):
                print(f"   {i}. {question}")
        
        if report.sources:
            print(f"\n" + "-"*60)
            print(f"📚 SOURCES ({len(report.sources)} found):")
            for i, source in enumerate(report.sources[:10], 1):  # Show first 10
                print(f"   {i}. {source}")
        
        print("\n" + "="*80)

    async def chat(self):
        """Interactive chat interface"""
        print("🤖 Deep Research Assistant (powered by Claude)")
        print("Ask me anything and I'll research it comprehensively!")
        print("Type 'quit' to exit\n")
        
        while True:
            try:
                query = input("🔍 What would you like me to research? ").strip()
                
                if query.lower() in ['quit', 'exit', 'bye']:
                    print("👋 Goodbye!")
                    break
                
                if not query:
                    continue
                
                # Perform research
                report = await self.researcher.research(query)
                
                # Display results
                self.display_report(report)
                
                # Save to conversation history
                self.conversation_history.append({
                    'query': query,
                    'report': report,
                    'timestamp': datetime.now()
                })
                
                # Ask if user wants to save or continue
                save_choice = input("\n💾 Save report to file? (y/n): ").lower()
                if save_choice == 'y':
                    filename = f"research_report_{datetime.now().strftime('%Y%m%d_%H%M%S')}.md"
                    with open(filename, 'w', encoding='utf-8') as f:
                        f.write(f"# {report.title}\n\n")
                        f.write(f"**Generated:** {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n\n")
                        f.write(f"## Query\n{query}\n\n")
                        f.write(f"## Executive Summary\n{report.summary}\n\n")
                        f.write(f"## Detailed Report\n{report.detailed_report}\n\n")
                        
                        if report.follow_up_questions:
                            f.write("## Follow-up Questions\n")
                            for q in report.follow_up_questions:
                                f.write(f"- {q}\n")
                            f.write("\n")
                        
                        if report.sources:
                            f.write("## Sources\n")
                            for source in report.sources:
                                f.write(f"- {source}\n")
                    
                    print(f"📁 Report saved as: {filename}")
                
                print("\n" + "-"*50 + "\n")
                
            except KeyboardInterrupt:
                print("\n👋 Goodbye!")
                break
            except Exception as e:
                print(f"❌ Error: {e}")
                continue

# Example usage functions
async def quick_research(query: str):
    """Quick research function for single queries"""
    researcher = DeepResearcher()
    report = await researcher.research(query)
    
    chat_interface = ChatInterface()
    chat_interface.display_report(report)
    
    return report

# Main execution
async def main_terminal():
    """Main function to run the terminal chat interface"""
    chat = ChatInterface()
    await chat.chat()

def main_gui():
    """Main function to run the GUI chat interface"""
    try:
        gui = GUIChatInterface()
        gui.run()
    except Exception as e:
        print(f"Error starting GUI: {e}")
        print("Falling back to terminal mode...")
        asyncio.run(main_terminal())

if __name__ == "__main__":
    # You can choose which interface to use:
    
    # Option 1: GUI Chat Interface (Default)
    main_gui()
    
    # Option 2: Terminal Chat Interface (uncomment to use)
    # asyncio.run(main_terminal())
    
    # Option 3: Quick single research (uncomment to use)
    # asyncio.run(quick_research("Latest developments in AI agents 2024"))