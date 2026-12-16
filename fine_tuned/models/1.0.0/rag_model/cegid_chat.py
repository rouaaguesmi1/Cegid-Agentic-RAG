"""
Cegid Retail Chat Assistant - Ready to Use
===========================================
Run: python cegid_chat.py
"""

import sys
from pathlib import Path

# Add parent to path
sys.path.insert(0, str(Path(__file__).parent))

from fast_rag_model import get_model


def main():
    print("\n" + "="*70)
    print("     🏢 CEGID RETAIL AI ASSISTANT - Fine-tuned & Ready")
    print("="*70)
    print("\n📌 Features:")
    print("   • Only answers Cegid Retail questions")
    print("   • Uses your prompt templates (QA, Troubleshooting, Procedures)")
    print("   • Ultra-fast responses (2-5 seconds)")
    print("\n💡 Commands:")
    print("   • Type 'mode fast' - Lightning fast responses")
    print("   • Type 'mode balanced' - Better quality")
    print("   • Type 'type qa' - Direct Q&A mode")
    print("   • Type 'type troubleshooting' - Troubleshooting mode")
    print("   • Type 'type procedure' - Step-by-step procedures")
    print("   • Type 'clear' - Clear GPU cache")
    print("   • Type 'exit' - Quit")
    print("-"*70)
    
    # Load model once
    print("\n⏳ Loading Cegid AI model...")
    model = get_model(prompt_type="qa")
    
    current_mode = "fast"
    current_type = "qa"
    
    while True:
        try:
            user_input = input(f"\n[{current_type.upper()}|{current_mode.upper()}] You: ").strip()
            
            # Handle commands
            if user_input.lower() in ['exit', 'quit']:
                print("\n👋 Thank you for using Cegid AI Assistant!\n")
                break
            
            elif user_input.lower() == 'clear':
                model.clear_cache()
                continue
            
            elif user_input.lower() == 'mode fast':
                current_mode = "fast"
                print("✓ FAST mode enabled")
                continue
            
            elif user_input.lower() == 'mode balanced':
                current_mode = "balanced"
                print("✓ BALANCED mode enabled")
                continue
            
            elif user_input.lower() == 'type qa':
                current_type = "qa"
                model = get_model(prompt_type="qa")
                print("✓ Q&A mode enabled")
                continue
            
            elif user_input.lower() == 'type troubleshooting':
                current_type = "troubleshooting"
                model = get_model(prompt_type="troubleshooting")
                print("✓ Troubleshooting mode enabled")
                continue
            
            elif user_input.lower() == 'type procedure':
                current_type = "procedure"
                model = get_model(prompt_type="procedure")
                print("✓ Procedure mode enabled")
                continue
            
            elif not user_input:
                continue
            
            # Generate response
            print("🤖 Cegid AI: ", end="", flush=True)
            import time
            start = time.time()
            answer = model.generate(user_input, mode=current_mode)
            elapsed = time.time() - start
            
            print(answer)
            print(f"\n[⏱️ {elapsed:.2f}s]")
            
        except KeyboardInterrupt:
            print("\n\n👋 Goodbye!\n")
            break
        except Exception as e:
            print(f"\n❌ Error: {e}")


if __name__ == "__main__":
    main()