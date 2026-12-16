"""
Interactive Test Script for Fast Cegid RAG Model
================================================
Run: python test.py
"""

import sys
import time
from pathlib import Path

# Add current directory to path
sys.path.insert(0, str(Path(__file__).parent))

from fast_rag_model import FastCegidRAGModel, get_model


def main():
    """Interactive test loop."""
    print("\n" + "="*60)
    print("     🤖 Cegid Retail RAG Model - Interactive Test")
    print("="*60)
    print("\nCommands:")
    print("  • Type any question to get an answer")
    print("  • Type 'fast' - Fast mode (default, 2-3x faster)")
    print("  • Type 'balanced' - Better quality but slower")
    print("  • Type 'clear' - Clear GPU cache")
    print("  • Type 'exit' - Exit program")
    print("-"*60)
    
    # Load model
    print("\n⏳ Loading model (first time may take 30-60 seconds)...")
    start_time = time.time()
    
    try:
        model = get_model()
        load_time = time.time() - start_time
        print(f"✓ Model loaded in {load_time:.1f} seconds\n")
    except Exception as e:
        print(f"\n❌ Failed to load model: {e}")
        print("\nMake sure the merged model exists in the 'merged' folder.")
        return
    
    # Settings
    current_mode = "fast"
    total_questions = 0
    total_time = 0
    
    # Main loop
    while True:
        try:
            # Get user input
            user_input = input(f"\n[{current_mode.upper()}] You: ").strip()
            
            # Check commands
            if user_input.lower() in ['exit', 'quit', 'q']:
                if total_questions > 0:
                    avg_time = total_time / total_questions
                    print(f"\n📊 Session Stats: {total_questions} questions, Avg {avg_time:.2f}s per answer")
                print("\n👋 Goodbye!\n")
                break
            
            elif user_input.lower() == 'clear':
                model.clear_cache()
                continue
            
            elif user_input.lower() == 'fast':
                current_mode = "fast"
                print("✓ Switched to FAST mode")
                continue
            
            elif user_input.lower() == 'balanced':
                current_mode = "balanced"
                print("✓ Switched to BALANCED mode")
                continue
            
            elif not user_input:
                continue
            
            # Generate response
            print("🤖 Assistant: ", end="", flush=True)
            
            start_time = time.time()
            answer = model.generate(user_input, mode=current_mode)
            end_time = time.time()
            
            response_time = end_time - start_time
            total_time += response_time
            total_questions += 1
            
            # Print answer
            print(answer)
            print(f"\n[⏱️ {response_time:.2f}s]")
            
        except KeyboardInterrupt:
            print("\n\n👋 Interrupted. Goodbye!\n")
            break
        except Exception as e:
            print(f"\n❌ Error: {e}")


if __name__ == "__main__":
    main()