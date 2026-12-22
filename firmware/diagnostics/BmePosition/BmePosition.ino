#include <Arduino.h>
#include <Wire.h>
#include <Adafruit_BME680.h>
Adafruit_BME680 bme(&Wire);
int reg(uint8_t a,uint8_t r){
  Wire.beginTransmission(a); Wire.write(r);
  if(Wire.endTransmission(false)!=0) return -1;
  if(Wire.requestFrom(a,(uint8_t)1)!=1) return -2;
  return Wire.read();
}
void setup(){
 Serial.begin(115200); delay(1200);
 for (uint32_t speed: {10000UL,50000UL,100000UL,400000UL}){
  Wire.end(); Wire.begin(21,22,speed); Wire.setTimeOut(100);
  Serial.printf("BUS %lu SDA=%d SCL=%d\n",(unsigned long)speed,digitalRead(21),digitalRead(22));
  for(uint8_t a=8;a<120;a++){
   Wire.beginTransmission(a);
   if(Wire.endTransmission()==0) Serial.printf("ACK 0x%02X\n",a);
  }
  for(uint8_t a: {0x76,0x77}){
   int id=reg(a,0xD0), variant=reg(a,0xF0);
   Serial.printf("ADDR 0x%02X chip=%d variant=%d\n",a,id,variant);
   if(id!=0x61) continue;
   if(!bme.begin(a)){Serial.println("LIB BEGIN FAILED");continue;}
   bme.setTemperatureOversampling(BME680_OS_2X);
   bme.setHumidityOversampling(BME680_OS_2X);
   bme.setPressureOversampling(BME680_OS_2X);
   bme.setIIRFilterSize(BME680_FILTER_SIZE_3);
   for(int heater=0;heater<2;heater++){
    bme.setGasHeater(heater?320:0,heater?150:0);
    for(int n=0;n<3;n++){
     bool ok=bme.performReading();
     Serial.printf("READ heater=%d ok=%d T=%.2f H=%.2f P=%lu G=%lu status=%d/%d\n",heater,ok,bme.temperature,bme.humidity,(unsigned long)bme.pressure,(unsigned long)bme.gas_resistance,reg(a,0x2B),reg(a,0x2C));
     delay(250);
    }
   }
  }
 }
 Serial.println("POSITION TEST DONE");
}
void loop(){delay(1000);}
