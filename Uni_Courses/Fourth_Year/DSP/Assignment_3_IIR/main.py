import numpy as np
import scipy.signal as signal
import matplotlib.pyplot as plt
from matplotlib.widgets import Button # So we can pause the real-time plotting graphs to examine the waveforms!
import time

# This is for Arduino Control
import pyfirmata2

# Import our own Watchdog class and the threading for starting the Watchdog in its own thread
import threading
from watchdog import Watchdog

# Import our own IIR Filter classes
from IIR_filter import DirectFormII, IIRFilter

# Reuse our CircularBuffer class from Assignment 2 to use as the buffer for incomming data
from CircularBuffer import CircularBuffer

# ========== If you want optional debugging, turn this one to 1 ==============
DEBUG = 0

# ====================== Arduino Setup =======================

arduino_Fs = 250  # Sampling frequency of the Arduino
sampling_interval = 1 / arduino_Fs

# Create an instance of the Arduino
PORT =  pyfirmata2.Arduino.AUTODETECT
#PORT = "/dev/cu.usbmodem21201"
board = pyfirmata2.Arduino(PORT)

# ===== LED SETUP =====

LED_PIN = 8

led = board.get_pin(f'd:{LED_PIN}:o')
led.write(0)  # LED initially off

# ====================== IMPORTANT DEFINES =======================

knock_patterns = {
   # "Basic 'fancy' knock": [0.43, 0.33, 0.15, 0.43],
    
    "CALL NINTENDO! MARIO IS": [0.15, 0.30, 0.30, 0.15, 0.30, 0.60],

    "GAME OF THRONES": [0.333, 0.167, 0.167, 0.333, 0.333, 0.167, 0.167, 0.333],

}

# Allow the high-pass filter to settle before detecting knocks
filter_settling_time = 5.0 
sampling_start_time = None

knock_max = 0.0
was_previous_max = False
samples_to_prev_detection = 1000

# Minimum separation between detected knocks (120 ms)
min_sample_spacing = int(arduino_Fs * 0.12)

# Minimum peak amplitude required to recognise a knock
minimum_knock_voltage = 20  # mV

# Filter to store the recent detected knocks -> store last 20 time stamped knocks
knock_timestamps_buffer = CircularBuffer(20)

# ===== LED CONTROL =====

def led_worker():

    led.write(1)      # Turn LED on
    time.sleep(2)     # Keep it on for 2 seconds
    led.write(0)      # Turn LED off

def run_LED_thread():

    # Run separately so knock detection is not blocked -> Another thread active :D
    threading.Thread(
        target=led_worker,
        daemon=True
    ).start()

# ========================= DATA STORAGE =============================

# Pre-prepare the IIR filter class so all parts of our code can use it
arduino_IIR_filter = IIRFilter(filters=[])

# Store the most recent x samples of each signal
# Correspond to approximately 5 seconds
recent_sample_count = arduino_Fs * 5

# Use our own CircularBuffer class to keep only the latest samples!
# Good use of pre-written and proofed code!
raw_data = CircularBuffer(recent_sample_count)
filtered_data = CircularBuffer(recent_sample_count)
time_data = CircularBuffer(recent_sample_count)


# Prevent plotting and Arduino callbacks from accessing buffers simultaneously
# When data is being updated, don't use it for plotting!
# When plotting the data, don't update it!
# This is a shared "flag" of sorts between the main thread and the callback
data_lock = threading.Lock()

# This is an "Event" flag which we will use to signal to the main tread to run the function
new_knock = threading.Event() 

# =================== PLOTTING PREPARATION ===================

# Flag to pause and resume plotting without stopping data acquisition
plot_paused = False

# Left column: raw Z
# Right column: filtered Z
fig, axes = plt.subplots(1, 2, figsize=(12, 5))

# Store the lines so we can update their data later
raw_line, = axes[0].plot([])
filtered_line, = axes[1].plot([])

axes[0].set_title("Z - Raw")
axes[1].set_title("Z - Filtered")

for ax in axes:
    ax.set_ylabel("Voltage (mV)")
    ax.set_xlabel("Time (s)")
    ax.grid()

# ===== ADD A PAUSE BUTTON ====

# Leave space for the pause button, and make sure the plots and nicely separated
plt.subplots_adjust(
    left=0.10,
    right=0.97,
    top=0.94,
    bottom=0.12,
    hspace=0.65,
    wspace=0.35
)

# Create the pause/resume button
button_axes = fig.add_axes([0.42, 0.02, 0.16, 0.05])
pause_button = Button(button_axes, "Pause")

# Toggle plotting whenever the button is clicked
def toggle_pause(event):

    global plot_paused

    plot_paused = not plot_paused

    if plot_paused:
        pause_button.label.set_text("Resume")
    else:
        pause_button.label.set_text("Pause")

    fig.canvas.draw_idle()
pause_button.on_clicked(toggle_pause)

def update_plots():

    # Retrieve the samples in chronological order from our circular buffers
    # Prevent the Arduino callback from modifying the buffers while we read them
    with data_lock:
        raw = raw_data.get_samples()
        filtered = filtered_data.get_samples()
        timestamps = time_data.get_samples()

    # Avoid running this when there are no samples yet
    if len(timestamps) == 0:
        return

    # Convert timestamps to seconds relative to the current time
    current_time = time.perf_counter()
    time_axis = [t - current_time for t in timestamps]

    # Update the raw and filtered plot lines
    raw_line.set_data(time_axis, raw)
    filtered_line.set_data(time_axis, filtered)

    # Display the last 5 seconds
    for ax in axes:
        ax.set_xlim(-5, 0)

    # Set fixed voltage ranges
    axes[0].set_ylim(1250, 1450)  # Raw signal
    axes[1].set_ylim(-150, 150)   # Filtered signal

# ============================== MAIN ================================

def main():

    # ======= STEP 1: Generate IIR Coefficients =======

    # Generate the SOS coefficients for 50 Hz removal
    # Make sure to convert the frequency to Nyquist normalization
    sos_50Hz = signal.butter(2, [45 / arduino_Fs * 2, 55 / arduino_Fs * 2], btype='bandstop', output='sos')

    # Remove DC, and associated drift, for stability when detecting thresholds -> use a highpass
    sos_DC = signal.butter(2, (0.5 / arduino_Fs * 2), btype='highpass', output='sos')

    # Combine the different filters into one SOS matrix
    # Combine the matrices vertically using np.vertical stack
    sos = np.vstack((sos_DC, sos_50Hz))

    # ======= STEP 2: Create Master IIR Filter to Hold the SOS chain =======
    
    # Already use the global instance -> 

    # ======= STEP 3: Fill the Main Filters with Individual 2nd order Filter Instances =======

    # 2.2 Direct Form II Filter in Python 
    for second_order_filter in sos:
        b = second_order_filter[:3] # FIR coefficients are the first three
        a = second_order_filter[3:] # IIR coefficients are the last three

        # Create an instance of the DirectFormII filter
        df2_filter = DirectFormII(b, a)

        # Add the filter instance to the master IIR filter
        arduino_IIR_filter.filters.append(df2_filter)

    # ======= STEP 4: Sample the Arduino Signal and Apply the Filter =======

    # Setup the Arduino Pins -> Only need the Z-axis
    z_pin = board.get_pin('a:0:i')

    # ======= Start the Watchdog =======
    
    global watchdog
    watchdog = Watchdog(samples_per_second= arduino_Fs, 
                        time_individual_callback=True)

    # Start watchdog monitoring on a separate thread -> makes sure watchdog is fully separate from main
    watchdog_thread = threading.Thread(
        target=watchdog.monitor_watchdog, # This is the function which runs on the separate thread
        daemon=True # Set this to be a background process, aka a Daemon
    )
    watchdog_thread.start()

    # ====== Start the callbacks for Z-pin ======

    # Record when acquisition begins -> wait the first 5 seconds for the filter to settle
    global sampling_start_time # initalize the start of the sampling
    sampling_start_time = time.perf_counter()

    z_pin.register_callback(Arduino_Data_Ready)
    z_pin.enable_reporting()

    # Sampling interval in miliseconds
    board.samplingOn(sampling_interval * 1000)
    # Explicitly enforce the sampling interval
    board.setSamplingInterval(4)

    # Enables interactive plotting
    plt.ion() 

    # Open the graph window without stopping the Python program
    plt.show(block=False)
    
    try:
        # Keep updating until the user closes the graph window
        # Main running WHILE loop!
        while plt.fignum_exists(fig.number):

            # Check the knock Event flag -> outside the callbacks' routine
            if new_knock.is_set():
                new_knock.clear()
                monitor_knock_patterns(knock_timestamps_buffer)

            # Stop the program if the watchdog detects a problem
            if watchdog.expired.is_set():
                print("Stopping: watchdog expired.")
                break

            # Only update the graphs when plotting is not paused
            if not plot_paused:
                update_plots()

            # Keep processing GUI events so the pause button remains responsive
            plt.pause(0.05)

    finally:
        # Turn off LED and close the Arduino connection when the program finishes
        led.write(0) 
        board.exit()
        

# ====================== KNOCK DETECTION ======================

def detect_knock(
    filter_output_sample,
    min_sample_spacing,
    was_previous_max,
    samples_to_prev_detection,
    previous_max_value,
    minimum_knock_voltage=50
):
    """
    Detect knocks using an adaptive maximum and falling-edge detection.
    """

    knock_detected = 0

    # Use absolute amplitude to detect positive and negative vibrations
    sample = abs(filter_output_sample)

    # Gradually decay the previous maximum
    max_value = previous_max_value * 0.99

    # Update the maximum when a larger amplitude is received
    if sample > max_value:

        max_value = sample
        was_previous_max = True

    # Detect the falling edge after a local maximum
    elif sample < max_value and was_previous_max:

        # Only detect if sufficient time has passed since the last knock
        # and the maximum amplitude exceeds the minimum threshold
        if (
            samples_to_prev_detection >= min_sample_spacing
            and max_value >= minimum_knock_voltage
        ):
            knock_detected = 1

        # Prevent the same maximum from being detected twice
        was_previous_max = False

    return knock_detected, max_value, was_previous_max

# ====================== KNOCK PATTERN RECOGNITION ======================

def monitor_knock_patterns(knock_buffer, tolerance_milliseconds=120):

    # Safely retrieve the latest knock timestamps
    with data_lock:
        timestamps = list(knock_buffer.get_samples())

    # Compare recent knocks against each pattern
    for person, pattern in knock_patterns.items():

        # Number of knocks required
        n = len(pattern) + 1

        if len(timestamps) < n:
            continue

        # Get the most recent knocks
        recent_knocks = timestamps[-n:]

        # Calculate intervals between consecutive knocks
        intervals = np.diff(recent_knocks)

        # Compare intervals with the expected pattern
        if np.all(
            np.abs(intervals - pattern) <= tolerance_milliseconds / 1000
        ):

            print(f"{person} detected!")

            # Turn the LED on for 2 seconds
            run_LED_thread()

            # Stop checking other patterns
            return

def Arduino_Data_Ready(voltage):
    start_time = time.perf_counter()

    # Start the callback watchdog 
    watchdog.pet_watchdog_on_callback_start()

    # Read and store the raw voltage
    # Arduino returns a normalized ADC reading between 0 - 1, need to scale to VREF = 5V
    # The voltage is now miliVolts
    arduino_raw_voltage = voltage * 5000.0 

    # Filter the voltage using our IIR filter
    filtered_voltage = arduino_IIR_filter.dofilter(arduino_raw_voltage)

    # ==== Update the real-time plotting ====

    # Write the raw, filtered and timestamp values together
    # ---> use the data_lock to make sure that the plotting in the Main thread doesn't read the data during writting
    # useful from the "threading" library!
    with data_lock:
        raw_data.append(arduino_raw_voltage)
        filtered_data.append(filtered_voltage)
        time_data.append(time.perf_counter())

    # ==== Apply the knock detection ====

    global knock_max, was_previous_max, samples_to_prev_detection

    # Ignore knock detection during the first 5 seconds
    # The filters still process incoming samples to remove the initial DC transient
    if time.perf_counter() - sampling_start_time >= filter_settling_time:

        # Count samples since the last detected knock
        samples_to_prev_detection += 1

        # Apply the adaptive peak detection algorithm
        knock_detected, knock_max, was_previous_max = detect_knock(
            filtered_voltage,
            min_sample_spacing,
            was_previous_max,
            samples_to_prev_detection,
            knock_max,
            minimum_knock_voltage
        )

        # A new knock has been detected
        if knock_detected:

            # Reset the counter
            samples_to_prev_detection = 0

            # Store the timestamp of the detected knock
            with data_lock:
                knock_timestamps_buffer.append(time.perf_counter())

            # Using the "Event" Flag, signal to the main thread to run the pattern recognition -> it takes too long do not run it here
            new_knock.set()

            print("KNOCK!")

            if DEBUG:
                print(f"Callback took: {(time.perf_counter() - start_time) * 1000:.3f} ms")

    # End of Callback
    watchdog.end_of_callback()


if __name__ == "__main__":
    main()