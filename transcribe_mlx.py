import os
import sys
import logging
from datetime import datetime, timedelta
import mlx_whisper
from pyannote.audio import Pipeline
import torch
import soundfile as sf
import json
import argparse

# Configuration
AUDIO_DIR = "/Users/chrisbazan/Documents/podcast-transcriber/to_transcribe"
TRANSCRIPT_DIR = "/Users/chrisbazan/Documents/podcast-transcriber/transcripts"
MODEL = "mlx-community/whisper-large-v3-turbo"  # Fast MLX-optimized model
HUGGINGFACE_TOKEN = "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"

# Setup logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler("mlx_transcriber.log"),
        logging.StreamHandler(sys.stdout)
    ]
)

def format_timestamp(seconds):
    """Convert seconds to SRT/VTT timestamp format"""
    td = timedelta(seconds=seconds)
    hours = int(td.total_seconds() // 3600)
    minutes = int((td.total_seconds() % 3600) // 60)
    secs = int(td.total_seconds() % 60)
    millis = int((td.total_seconds() % 1) * 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{millis:03d}"

def format_timestamp_vtt(seconds):
    """Convert seconds to VTT timestamp format (uses . instead of ,)"""
    return format_timestamp(seconds).replace(',', '.')

def assign_speakers_to_segments(segments, diarization_output):
    """Assign speaker labels to transcription segments based on overlap"""
    speaker_segments = []
    
    # Get the actual diarization annotation from the output object
    # DiarizeOutput has a 'speaker_diarization' attribute which is the annotation
    diarization = diarization_output.speaker_diarization
    
    for segment in segments:
        seg_start = segment['start']
        seg_end = segment['end']
        seg_mid = (seg_start + seg_end) / 2
        
        # Find which speaker is talking at the midpoint of this segment
        speaker = None
        
        # Iterate through the annotation timeline
        for turn, track, spk in diarization.itertracks(yield_label=True):
            if turn.start <= seg_mid <= turn.end:
                speaker = spk
                break
        
        speaker_segments.append({
            'start': seg_start,
            'end': seg_end,
            'text': segment['text'],
            'speaker': speaker if speaker else 'UNKNOWN'
        })
    
    return speaker_segments

def transcribe_with_diarization(audio_path, output_dir):
    """Transcribe audio file with speaker diarization"""
    filename = os.path.basename(audio_path)
    base_name = os.path.splitext(filename)[0]
    
    logging.info(f"Starting transcription: {filename}")
    start_time = datetime.now()
    
    try:
        # Step 1: Transcribe with MLX Whisper (uses M1 GPU)
        logging.info("  [1/3] Transcribing audio with MLX Whisper...")
        result = mlx_whisper.transcribe(
            audio_path,
            path_or_hf_repo=MODEL,
            language="en",
            word_timestamps=False
        )
        
        # Step 2: Perform speaker diarization
        logging.info("  [2/3] Performing speaker diarization...")
        
        # Load audio with soundfile (works without torchcodec)
        waveform, sample_rate = sf.read(audio_path)
        
        # Convert to torch tensor and add channel dimension if needed
        waveform = torch.from_numpy(waveform).float()
        if waveform.ndim == 1:
            waveform = waveform.unsqueeze(0)  # Add channel dimension for mono
        else:
            waveform = waveform.transpose(0, 1)  # Transpose to (channels, samples)
        
        # Create audio dictionary format that pyannote expects
        audio_dict = {
            "waveform": waveform,
            "sample_rate": sample_rate
        }
        
        # Initialize diarization pipeline with MPS device for GPU acceleration
        logging.info("  Loading diarization model on MPS (M1 GPU)...")
        diarization_pipeline = Pipeline.from_pretrained(
            "pyannote/speaker-diarization-3.1",
            token=HUGGINGFACE_TOKEN
        )
        
        # CRITICAL: Move pipeline to MPS device for GPU acceleration
        if torch.backends.mps.is_available():
            logging.info("  Moving diarization pipeline to MPS device...")
            diarization_pipeline.to(torch.device("mps"))
        else:
            logging.warning("  MPS not available, using CPU (will be slow)")
        
        # Run diarization on the audio dictionary
        logging.info("  Running diarization on audio...")
        diarization = diarization_pipeline(audio_dict)
        
        # Step 3: Assign speakers to segments
        logging.info("  [3/3] Assigning speakers to segments...")
        speaker_segments = assign_speakers_to_segments(result['segments'], diarization)
        
        # Create output directories
        for subdir in ['txt', 'json', 'srt', 'vtt']:
            os.makedirs(os.path.join(output_dir, subdir), exist_ok=True)
        
        # Save TXT format with speakers
        txt_path = os.path.join(output_dir, "txt", f"{base_name}.txt")
        with open(txt_path, 'w') as f:
            current_speaker = None
            for seg in speaker_segments:
                if seg['speaker'] != current_speaker:
                    f.write(f"\n[{seg['speaker']}]\n")
                    current_speaker = seg['speaker']
                f.write(f"{seg['text'].strip()}\n")
        
        # Save JSON format
        json_path = os.path.join(output_dir, "json", f"{base_name}.json")
        json_data = {
            'segments': speaker_segments,
            'text': result['text'],
            'language': result.get('language', 'en')
        }
        with open(json_path, 'w') as f:
            json.dump(json_data, f, indent=2)
        
        # Save SRT format
        srt_path = os.path.join(output_dir, "srt", f"{base_name}.srt")
        with open(srt_path, 'w') as f:
            for i, seg in enumerate(speaker_segments, 1):
                f.write(f"{i}\n")
                f.write(f"{format_timestamp(seg['start'])} --> {format_timestamp(seg['end'])}\n")
                f.write(f"[{seg['speaker']}] {seg['text'].strip()}\n\n")
        
        # Save VTT format
        vtt_path = os.path.join(output_dir, "vtt", f"{base_name}.vtt")
        with open(vtt_path, 'w') as f:
            f.write("WEBVTT\n\n")
            for seg in speaker_segments:
                f.write(f"{format_timestamp_vtt(seg['start'])} --> {format_timestamp_vtt(seg['end'])}\n")
                f.write(f"[{seg['speaker']}] {seg['text'].strip()}\n\n")
        
        elapsed = (datetime.now() - start_time).total_seconds()
        logging.info(f"✅ Completed in {elapsed:.1f}s: {filename}")
        logging.info(f"   Saved TXT: {txt_path}")
        logging.info(f"   Saved JSON: {json_path}")
        logging.info(f"   Saved SRT: {srt_path}")
        logging.info(f"   Saved VTT: {vtt_path}")
        
        # Show speaker summary
        speakers = set(seg['speaker'] for seg in speaker_segments)
        logging.info(f"   Detected {len(speakers)} speaker(s): {', '.join(sorted(speakers))}")
        
        return True, vtt_path
        
    except Exception as e:
        logging.error(f"❌ Failed: {filename} - {e}")
        import traceback
        logging.error(traceback.format_exc())
        return False, None

def main():
    # Parse command line arguments
    parser = argparse.ArgumentParser(description='Transcribe audio with MLX Whisper and speaker diarization')
    parser.add_argument('audio_file', nargs='?', help='Path to a specific audio file to transcribe')
    parser.add_argument('--output-dir', '-o', help='Output directory for transcripts (default: standard transcript dir)')
    args = parser.parse_args()
    
    # Determine output directory
    output_dir = args.output_dir if args.output_dir else TRANSCRIPT_DIR
    
    logging.info("Starting MLX Whisper transcription with diarization")
    logging.info(f"Using model: {MODEL}")
    
    # If a specific file was provided, transcribe just that file
    if args.audio_file:
        audio_path = os.path.abspath(args.audio_file)
        
        if not os.path.exists(audio_path):
            logging.error(f"Audio file does not exist: {audio_path}")
            sys.exit(1)
        
        logging.info(f"Transcribing single file: {audio_path}")
        logging.info(f"Output directory: {output_dir}")
        
        success, vtt_path = transcribe_with_diarization(audio_path, output_dir)
        
        if success:
            # Print the VTT path to stdout for easy capture by automation scripts
            print(f"VTT_OUTPUT:{vtt_path}")
            sys.exit(0)
        else:
            sys.exit(1)
    
    # Otherwise, process all files in the audio directory (original behavior)
    logging.info(f"Audio directory: {AUDIO_DIR}")
    logging.info(f"Output directory: {output_dir}")
    
    # Check if audio directory exists
    if not os.path.exists(AUDIO_DIR):
        logging.error(f"Audio directory does not exist: {AUDIO_DIR}")
        sys.exit(1)
    
    # Find audio files
    audio_files = [f for f in os.listdir(AUDIO_DIR) 
                   if f.lower().endswith(('.mp3', '.wav', '.m4a'))]
    
    if not audio_files:
        logging.info("No audio files found to transcribe")
        return
    
    logging.info(f"Found {len(audio_files)} audio file(s) to transcribe")
    
    processed = 0
    skipped = 0
    errors = 0
    
    for filename in audio_files:
        base_name = os.path.splitext(filename)[0]
        txt_path = os.path.join(output_dir, "txt", f"{base_name}.txt")
        
        # Skip if already transcribed
        if os.path.exists(txt_path):
            logging.info(f"⏭️  Skipping (already transcribed): {filename}")
            skipped += 1
            continue
        
        audio_path = os.path.join(AUDIO_DIR, filename)
        success, _ = transcribe_with_diarization(audio_path, output_dir)
        if success:
            processed += 1
        else:
            errors += 1
    
    logging.info("=" * 50)
    logging.info("Transcription Summary:")
    logging.info(f"  Processed: {processed}")
    logging.info(f"  Skipped: {skipped}")
    logging.info(f"  Errors: {errors}")
    logging.info("=" * 50)

if __name__ == "__main__":
    main()
