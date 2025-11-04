import json
import os
import sys

def extract_and_save_indices(input_path: str, output_path: str) -> int:
    """
    Reads the entire input file, assumes it is a single JSON array containing
    multiple objects, extracts the 'index' value from each object, writes
    the indices to an output file, and returns the total count.
    """
    count = 0
    
    # 1. Input File Existence Check
    if not os.path.exists(input_path):
        print(f"Error: Input file not found at '{input_path}'", file=sys.stderr)
        return 0

    print(f"Reading from: {input_path} (Assuming single JSON Array structure)")
    print(f"Writing indices to: {output_path}")

    try:
        # 2. Read ENTIRE file content
        with open(input_path, 'r') as infile:
            raw_content = infile.read()
        
        # 3. Parse the entire content as a single JSON array
        # This will load the structure: [ {obj1}, {obj2}, ... ]
        data_list = json.loads(raw_content)

        if not isinstance(data_list, list):
            print(f"Error: JSON file root is not a list/array. Found type: {type(data_list)}", file=sys.stderr)
            return 0
        
        # 4. Iterate over the list of JSON objects and extract 'index'
        with open(output_path, 'w') as outfile:
            for item in data_list:
                # Check for the target key and ensure it's a string
                if isinstance(item, dict) and "index" in item and isinstance(item["index"], str):
                    index_value = item["index"]
                    
                    # Write the extracted value to the output file
                    outfile.write(index_value + '\n')
                    count += 1
                        
        return count

    except json.JSONDecodeError as e:
        print(f"Error: Failed to parse file as a single JSON array. Details: {e}", file=sys.stderr)
        # Suggesting the user check for non-JSON lines or structure errors
        print(f"Hint: Check if the file is truly a single valid JSON array.", file=sys.stderr)
        return 0
    except IOError as e:
        print(f"An I/O error occurred: {e}", file=sys.stderr)
        return 0
    except Exception as e:
        print(f"An unexpected error occurred: {e}", file=sys.stderr)
        return 0


if __name__ == "__main__":
    # Define file paths
    INPUT_FILE = "xrpl_ledger_state_25000000.json"
    OUTPUT_FILE = "extracted_indices.txt"
    
    # Run the extraction function
    total_found = extract_and_save_indices(INPUT_FILE, OUTPUT_FILE)

    if total_found > 0:
        print(f"\n✅ Extraction successful!")
    else:
        # If the file was not found (and the error message was printed inside the function)
        # or if no index values were found, this message will be shown.
        print(f"\n⚠️ Process finished. Check console for file errors (file not found or JSON decode error).")
        
    print(f"Total indices found and written to '{OUTPUT_FILE}': {total_found}")
