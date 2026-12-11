#!/usr/bin/env python3
"""
Script to extract city numbers for all cities in Zameen dropdown
"""

import re
import time
import json
import csv
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.chrome.service import Service
from selenium.common.exceptions import TimeoutException, NoSuchElementException
from webdriver_manager.chrome import ChromeDriverManager

class ZameenCityNumberExtractor:
    def __init__(self, headless=False):
        """
        Initialize the Zameen city number extractor
        
        Args:
            headless (bool): Whether to run browser in headless mode
        """
        self.driver = None
        self.wait = None
        self.headless = headless
        self.city_data = []
        
    def setup_driver(self):
        """Setup Chrome WebDriver with appropriate options"""
        chrome_options = Options()
        
        if self.headless:
            chrome_options.add_argument("--headless")
        
        # Add other useful options
        chrome_options.add_argument("--no-sandbox")
        chrome_options.add_argument("--disable-dev-shm-usage")
        chrome_options.add_argument("--disable-blink-features=AutomationControlled")
        chrome_options.add_experimental_option("excludeSwitches", ["enable-automation"])
        chrome_options.add_experimental_option('useAutomationExtension', False)
        
        # Set user agent to avoid detection
        chrome_options.add_argument("--user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")
        
        try:
            # Use webdriver-manager to automatically manage Chrome driver
            service = Service(ChromeDriverManager().install())
            self.driver = webdriver.Chrome(service=service, options=chrome_options)
            self.driver.execute_script("Object.defineProperty(navigator, 'webdriver', {get: () => undefined})")
            self.wait = WebDriverWait(self.driver, 10)
            print("Chrome WebDriver initialized successfully")
        except Exception as e:
            print(f"Error initializing WebDriver: {e}")
            raise
    
    def extract_city_info_from_url(self, url):
        """
        Extract city name and number from Zameen URL
        
        Args:
            url (str): Zameen URL in format https://www.zameen.com/Homes/{city_name}-{city_num}-{page_num}.html
            
        Returns:
            tuple: (city_name, city_num, page_num) or (None, None, None) if parsing fails
        """
        try:
            # Pattern to match: /Homes/{city_name}-{city_num}-{page_num}.html
            pattern = r'/Homes/([^/]+)-(\d+)-(\d+)\.html'
            match = re.search(pattern, url)
            
            if match:
                city_name = match.group(1)
                city_num = match.group(2)
                page_num = match.group(3)
                return city_name, city_num, page_num
            else:
                print(f"Could not parse city info from URL: {url}")
                return None, None, None
                
        except Exception as e:
            print(f"Error extracting city info from URL: {e}")
            return None, None, None
    
    def navigate_to_url(self, url):
        """
        Navigate to the specified URL
        
        Args:
            url (str): URL to navigate to
        """
        try:
            print(f"Navigating to: {url}")
            self.driver.get(url)
            
            # Wait for page to load
            self.wait.until(EC.presence_of_element_located((By.TAG_NAME, "body")))
            time.sleep(2)  # Additional wait for dynamic content
            
            print("Page loaded successfully")
            return True
            
        except TimeoutException:
            print("Timeout waiting for page to load")
            return False
        except Exception as e:
            print(f"Error navigating to URL: {e}")
            return False
    
    def click_city_filter(self):
        """
        Click the city filter dropdown
        
        Returns:
            bool: True if successful, False otherwise
        """
        try:
            # Wait for and click the city filter dropdown
            city_filter = self.wait.until(
                EC.element_to_be_clickable((By.CSS_SELECTOR, 'div[role="button"][aria-label="City filter"]'))
            )
            
            print("Found city filter dropdown")
            city_filter.click()
            print("Clicked city filter dropdown")
            
            # Wait for dropdown to open
            time.sleep(1)
            return True
            
        except TimeoutException:
            print("Timeout waiting for city filter dropdown")
            return False
        except Exception as e:
            print(f"Error clicking city filter: {e}")
            return False
    
    def get_all_city_names(self):
        """
        Get all city names from the dropdown
        
        Returns:
            list: List of city names
        """
        try:
            # Wait for the dropdown options to be visible
            self.wait.until(
                EC.presence_of_element_located((By.CSS_SELECTOR, 'div[role="listbox"] button[aria-label]'))
            )
            
            # Find all city buttons in the dropdown
            city_buttons = self.driver.find_elements(By.CSS_SELECTOR, 'div[role="listbox"] button[aria-label]')
            
            city_names = []
            for button in city_buttons:
                city_name = button.get_attribute('aria-label')
                if city_name and city_name != "Close":
                    city_names.append(city_name)
            
            print(f"Found {len(city_names)} cities in dropdown")
            return city_names
                
        except TimeoutException:
            print("Timeout waiting for city options")
            return []
        except Exception as e:
            print(f"Error getting city names: {e}")
            return []
    
    def select_city_by_name(self, target_city_name):
        """
        Select a specific city by name from the dropdown
        
        Args:
            target_city_name (str): Name of the city to select
            
        Returns:
            bool: True if successful, False otherwise
        """
        try:
            # Wait for the dropdown options to be visible
            self.wait.until(
                EC.presence_of_element_located((By.CSS_SELECTOR, 'div[role="listbox"] button[aria-label]'))
            )
            
            # Find all city buttons in the dropdown
            city_buttons = self.driver.find_elements(By.CSS_SELECTOR, 'div[role="listbox"] button[aria-label]')
            
            # Find the target city
            for button in city_buttons:
                city_name = button.get_attribute('aria-label')
                if city_name == target_city_name:
                    print(f"Selecting city: {city_name}")
                    
                    button.click()
                    print(f"Clicked on {city_name}")
                    
                    # Try to close the dropdown if there's a close button
                    try:
                        close_button = self.driver.find_element(By.CSS_SELECTOR, 'button[aria-label="Close"]')
                        close_button.click()
                        print("Closed dropdown")
                    except NoSuchElementException:
                        print("No close button found, dropdown may close automatically")
                    
                    # Wait for page to reload/redirect
                    time.sleep(3)
                    return True
            
            print(f"City '{target_city_name}' not found in dropdown")
            return False
                
        except TimeoutException:
            print("Timeout waiting for city options")
            return False
        except Exception as e:
            print(f"Error selecting city by name: {e}")
            return False
    
    def get_current_url(self):
        """Get the current URL of the page"""
        try:
            current_url = self.driver.current_url
            return current_url
        except Exception as e:
            print(f"Error getting current URL: {e}")
            return None
    
    def extract_all_city_numbers(self, start_url="https://www.zameen.com/Homes/Islamabad-3-1.html"):
        """
        Extract city numbers for all cities
        
        Args:
            start_url (str): Starting URL
            
        Returns:
            list: List of city data with names and numbers
        """
        try:
            # Navigate to starting URL
            if not self.navigate_to_url(start_url):
                return []
            
            # Get initial city info
            city_name, city_num, page_num = self.extract_city_info_from_url(start_url)
            if city_name and city_num:
                self.city_data.append({
                    'city_name': city_name,
                    'city_num': city_num,
                    'page_num': page_num,
                    'url': start_url
                })
                print(f"Initial city: {city_name}-{city_num}")
            
            # Click city filter to get all city names
            if not self.click_city_filter():
                print("Failed to click city filter")
                return []
            
            # Get all city names
            all_city_names = self.get_all_city_names()
            if not all_city_names:
                print("No cities found in dropdown")
                return []
            
            print(f"Processing {len(all_city_names)} cities...")
            
            # Process each city
            for i, city_name in enumerate(all_city_names):
                print(f"\n--- Processing city {i+1}/{len(all_city_names)}: {city_name} ---")
                
                # Skip if already processed
                already_processed = any(
                    city['city_name'] == city_name 
                    for city in self.city_data
                )
                
                if already_processed:
                    print(f"City {city_name} already processed, skipping...")
                    continue
                
                # Click city filter
                if not self.click_city_filter():
                    print("Failed to click city filter")
                    continue
                
                # Select the city
                if not self.select_city_by_name(city_name):
                    print(f"Failed to select city: {city_name}")
                    continue
                
                # Get new URL and extract city info
                new_url = self.get_current_url()
                if new_url:
                    new_city_name, new_city_num, new_page_num = self.extract_city_info_from_url(new_url)
                    if new_city_name and new_city_num:
                        self.city_data.append({
                            'city_name': new_city_name,
                            'city_num': new_city_num,
                            'page_num': new_page_num,
                            'url': new_url
                        })
                        print(f"Extracted: {new_city_name}-{new_city_num}")
                    else:
                        print(f"Could not extract city info for {city_name}")
                else:
                    print(f"Could not get URL for {city_name}")
                
                # Small delay between operations
                time.sleep(1)
            
            return self.city_data
            
        except Exception as e:
            print(f"Error in city number extraction: {e}")
            return self.city_data
    
    def save_city_data(self, filename="all_city_numbers.json"):
        """
        Save extracted city data to JSON file
        
        Args:
            filename (str): Name of the file to save data to
        """
        try:
            filepath = f"Zameen/Data/{filename}"
            
            with open(filepath, 'w', encoding='utf-8') as f:
                json.dump(self.city_data, f, indent=2, ensure_ascii=False)
            
            print(f"City data saved to {filepath}")
            
        except Exception as e:
            print(f"Error saving city data: {e}")
    
    def save_city_data_csv(self, filename="all_city_numbers.csv"):
        """
        Save extracted city data to CSV file
        
        Args:
            filename (str): Name of the CSV file to save data to
        """
        try:
            filepath = f"Zameen/Data/{filename}"
            
            with open(filepath, 'w', newline='', encoding='utf-8') as f:
                writer = csv.writer(f)
                writer.writerow(['City Name', 'City Number', 'Page Number', 'URL'])
                
                for city in self.city_data:
                    writer.writerow([
                        city['city_name'],
                        city['city_num'],
                        city['page_num'],
                        city['url']
                    ])
            
            print(f"City data saved to {filepath}")
            
        except Exception as e:
            print(f"Error saving city data to CSV: {e}")
    
    def close_driver(self):
        """Close the WebDriver"""
        if self.driver:
            self.driver.quit()
            print("WebDriver closed")
    
    def run_extraction(self, start_url="https://www.zameen.com/Homes/Islamabad-3-1.html", save_data=True):
        """
        Run the complete city number extraction
        
        Args:
            start_url (str): Starting URL
            save_data (bool): Whether to save data to files
            
        Returns:
            list: List of extracted city data
        """
        try:
            # Setup driver
            self.setup_driver()
            
            # Run extraction
            city_data = self.extract_all_city_numbers(start_url)
            
            # Save data if requested
            if save_data and city_data:
                self.save_city_data()
                self.save_city_data_csv()
            
            # Print summary
            print(f"\n--- Extraction Summary ---")
            print(f"Extracted {len(city_data)} cities:")
            for i, city in enumerate(city_data, 1):
                print(f"{i:3d}. {city['city_name']:<25} - {city['city_num']}")
            
            return city_data
            
        except Exception as e:
            print(f"Error in extraction workflow: {e}")
            return []
        finally:
            # Always close the driver
            self.close_driver()

def main():
    """Main function to run the city number extraction"""
    # Starting URL
    start_url = "https://www.zameen.com/Homes/Islamabad-3-1.html"
    
    # Create extraction instance
    extractor = ZameenCityNumberExtractor(headless=False)  # Set to True for headless mode
    
    # Run extraction
    city_data = extractor.run_extraction(
        start_url=start_url,
        save_data=True
    )
    
    if city_data:
        print(f"\n✅ Successfully extracted {len(city_data)} city numbers")
        print("Data saved to:")
        print("- Zameen/Data/all_city_numbers.json")
        print("- Zameen/Data/all_city_numbers.csv")
    else:
        print("\n❌ No city data was extracted")

if __name__ == "__main__":
    main()


